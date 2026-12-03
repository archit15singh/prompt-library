"""Fast deterministic checks of the library's core contracts."""

from contextlib import redirect_stderr
from io import StringIO
import json
import os
from pathlib import Path
import tempfile
import unittest

from prompt_library import search, validated_groups
from prompt_library_backfill import archive_path, month_window
from prompt_library_runtime import excerpt, model_payload, redact, token_usage, write_json
from prompt_library_sources import collect, evidence, examples_for, occurrences, origin


class RuntimeTest(unittest.TestCase):
    def test_known_credential_shapes_are_scrubbed_without_modifying_input(self):
        cases = [
            ("token= synthetic-value", "synthetic-value"),
            ('password="synthetic phrase"', "synthetic phrase"),
            ("https://fixture-user:fixture-pass@example.invalid", "fixture-pass"),
            ("Bearer " + "Synthetic" * 3, "Synthetic" * 3),
            ("-----BEGIN PRIVATE KEY-----\nsynthetic-material", "synthetic-material"),
            ("gh" + "p_" + "Fixture" * 4, "Fixture" * 4),
        ]
        for raw, secret in cases:
            with self.subTest(raw=raw):
                data = {"items": [raw, 3, "plain text"]}
                clean, count = model_payload(data)
                self.assertEqual(data["items"][0], raw)
                self.assertNotIn(secret, clean["items"][0])
                self.assertEqual(clean["items"][1:], [3, "plain text"])
                self.assertEqual(count, 1)
                self.assertEqual(model_payload(clean), (clean, 0))

    def test_excerpts_scrub_before_truncation(self):
        prompt = {"id": "1", "text": "Bearer " + "Synthetic" * 3}
        self.assertEqual(excerpt(prompt, 11), ({"id": "1", "text": "Bearer [RED"}, 1))
        self.assertEqual(redact("Review the token budget"), ("Review the token budget", 0))

    def test_token_usage_counts_completed_turns_and_rejects_invalid_values(self):
        rows = [
            "not JSON",
            json.dumps({"type": "item.completed", "usage": {"output_tokens": 500}}),
            json.dumps({"type": "turn.completed", "usage": {"input_tokens": 100, "cached_input_tokens": 40,
                                                           "output_tokens": 7, "reasoning_output_tokens": True}}),
            json.dumps({"type": "turn.completed", "usage": {"input_tokens": 20, "cached_input_tokens": -1,
                                                           "output_tokens": "8", "reasoning_output_tokens": 2}}),
        ]
        self.assertEqual(token_usage("\n".join(rows).encode()), {
            "input_tokens": 120, "cached_input_tokens": 40, "uncached_input_tokens": 80,
            "output_tokens": 7, "reasoning_output_tokens": 2,
        })

    def test_failed_serialization_keeps_the_private_snapshot(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "library.json"
            write_json(path, {"value": "previous"})
            with self.assertRaises(TypeError):
                write_json(path, {"value": object()})
            self.assertEqual(json.loads(path.read_text()), {"value": "previous"})
            self.assertEqual(path.stat().st_mode & 0o777, 0o600)
            self.assertEqual(list(path.parent.iterdir()), [path])


class SourcesTest(unittest.TestCase):
    def test_invalid_jsonl_row_does_not_skip_the_next_record(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "session.jsonl"
            path.write_text('bad json\n{"role":"user","content":"Keep this"}\n')
            with redirect_stderr(StringIO()) as errors:
                rows = list(occurrences(path))
            self.assertIn("session.jsonl:1", errors.getvalue())
            self.assertEqual([(source["record"], text) for source, text in rows], [(2, "Keep this")])

    def test_json_export_keeps_text_and_ignores_system_messages_and_wrappers(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "export.json"
            path.write_text(json.dumps({"items": [
                {"role": "assistant", "content": "Do not import me"},
                {"role": "user", "content": [
                    {"type": "input_text", "text": "<environment_context>example</environment_context>"},
                    {"type": "input_image", "text": "ignored"},
                    {"type": "input_text", "text": "First"},
                    {"type": "text", "text": "Second"},
                ]},
            ]}))
            actual = list(occurrences(path))
            self.assertEqual([(src["origin"], src["record"], text) for src, text in actual],
                             [("unknown", 2, "First\n\nSecond")])

    def test_event_and_message_representations_keep_real_repetitions(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "session.jsonl"
            rows = [{"type": "session_meta", "payload": {"source": "cli", "id": "human"}}]
            rows += [{"type": "event_msg", "payload": {"type": "user_message", "message": "Repeat"}}] * 2
            rows += [{"payload": {"role": "user", "content": "Repeat"}}] * 2
            rows += [{"payload": {"role": "user", "content": "Message only"}}]
            path.write_text("\n".join(map(json.dumps, rows)))
            prompts = collect([path])
            self.assertEqual({p["text"]: [s["record"] for s in p["sources"]] for p in prompts},
                             {"Repeat": [3, 2], "Message only": [6]})

    def test_selection_folds_duplicates_across_source_files(self):
        with tempfile.TemporaryDirectory() as tmp:
            files = []
            for index, texts in enumerate((("old", "shared"), ("new", "shared"))):
                path = Path(tmp) / f"session-{index}.json"
                path.write_text(json.dumps([{"role": "user", "content": text} for text in texts]))
                os.utime(path, (index + 1, index + 1))
                files.append(path)
            prompts = collect(files, limit=2)
            self.assertEqual([p["text"] for p in prompts], ["shared", "new"])
            self.assertEqual(len(prompts[0]["sources"]), 2)

    def test_real_session_evidence_ignores_automated_origins_and_diversifies_examples(self):
        self.assertEqual(origin({"source": "vscode", "parent_thread_id": "parent"}), "spawned")
        self.assertEqual(origin({"source": "exec"}), "scripted")
        self.assertEqual(origin({"source": "future-source"}), "unknown")
        prompts = [
            {"text": text, "sources": [{"session_id": session, "origin": kind}]}
            for text, session, kind in (("a", "one", "human"), ("b", "one", "human"), ("c", "two", "human"),
                                        ("d", "agent", "spawned"))
        ]
        self.assertEqual(evidence(prompts), {"distinct_prompts": 4, "occurrences": 4, "human_sessions": 2,
                                             "sources": {"human": 3, "spawned": 1}})
        self.assertEqual([p["text"] for p in examples_for(prompts, 2)], ["a", "c"])


class CurationTest(unittest.TestCase):
    def test_valid_group_maps_originals_normalizes_families_and_checks_skills(self):
        original = {"id": "1", "text": "Original", "sources": []}
        group = {"title": "Review", "family": "Review   changes ", "when": "For changes",
                 "template": "Review {{change}}", "keywords": ["review"], "skills": ["known", "typo", "known"],
                 "prompt_ids": ["1"], "representative_ids": ["1"]}
        result = validated_groups({"groups": [group]}, [original], {"known": ""})[0]
        self.assertEqual(result["family"], "Review changes")
        self.assertEqual(result["skills"], ["known"])
        self.assertEqual(result["prompts"], [original])

    def test_group_validation_rejects_duplicate_assignments(self):
        group = {"title": "Review", "family": "Review", "when": "For changes",
                 "template": "Review {{change}}", "keywords": [], "skills": [],
                 "prompt_ids": ["1", "1"], "representative_ids": ["1"]}
        with self.assertRaisesRegex(ValueError, "exactly one group"):
            validated_groups({"groups": [group]}, [{"id": "1", "text": "review"}], {})

    def test_equally_relevant_workflows_prefer_confirmed_recurrence(self):
        group = {"title": "Review code", "when": "Code is changed",
                 "template": "Review {{code}}", "keywords": [], "skills": []}
        few = {**group, "family": "Family A", "prompts": [{"text": "review", "sources": []}]}
        many = {**group, "family": "Family B", "prompts": [{"text": "review", "sources": [
            {"origin": "human", "session_id": "one"}, {"origin": "human", "session_id": "two"},
        ]}]}
        self.assertEqual(search([few, many], "review code", 1), [many])
        self.assertEqual(search([few, many], "please", 3), [])

    def test_month_boundary_tracks_timezone_offset_changes_and_project_paths(self):
        start, end = month_window("2026-03", "America/New_York")
        self.assertEqual(start.isoformat(), "2026-03-01T00:00:00-05:00")
        self.assertEqual(end.isoformat(), "2026-04-01T00:00:00-04:00")
        self.assertEqual(month_window("2026-12", "UTC")[1].year, 2027)
        with self.assertRaisesRegex(ValueError, "Unknown time zone"):
            month_window("2026-12", "Invalid/Zone")
        # Same basename in different workspaces must yield separate archives.
        library = Path("library.json")
        self.assertNotEqual(archive_path(library, "2026-03", Path("one/app")),
                            archive_path(library, "2026-03", Path("two/app")))
