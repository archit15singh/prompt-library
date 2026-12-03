import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
GROUPS = {"groups": [
    {"title": "Documentation review", "when": "Review setup instructions",
     "keywords": ["README"], "skills": ["doc-review", "imaginary"],
     "template": "Review {{patch}} and cite findings", "prompt_ids": ["3", "4"]},
    {"title": "Meeting actions", "when": "Extract meeting follow-ups",
     "keywords": ["meeting"], "skills": [],
     "template": "Extract owners from {{notes}}", "prompt_ids": ["1", "2"]},
]}


class CLITest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.directory = Path(temp.name)
        self.library = self.directory / "library.json"
        self.env = dict(os.environ, PATH=f"{self.directory}:{os.environ['PATH']}")
        runner = self.directory / "codex"
        runner.write_text(f"""#!{sys.executable}
import json, os, pathlib, sys
args = sys.argv
assert '--ephemeral' in args and '--ignore-user-config' in args
assert args[args.index('--sandbox') + 1] == 'read-only'
request = json.loads(sys.stdin.read().splitlines()[-1])
schema = json.loads(pathlib.Path(args[args.index('--output-schema') + 1]).read_text())
with open({str(self.directory / 'calls')!r}, 'a') as log:
    log.write('called\\n')
response = {GROUPS!r}
if os.getenv('BACKFILL'):
    if 'examples' in request:
        for group in response['groups']:
            del group['prompt_ids']
    else:
        assignments = {{p['id']: ('g2' if 'meeting' in p['text'] else 'g1') for p in request['prompts']}}
        if os.getenv('FAIL_BATCH') in assignments:
            assignments.pop(os.getenv('FAIL_BATCH'))
        response = {{'assignments': assignments}}
        assert '$defs' in schema
else:
    assert len(request['prompts']) == 4
    assert 'doc-review' in request['skills']
if os.getenv('VERIFY_REDACTION'):
    serialized = json.dumps(request)
    assert os.environ['VERIFY_REDACTION'] not in serialized
    if 'examples' in request or any('credentials' in p['text'] for p in request.get('prompts', [])):
        assert '[REDACTED]' in serialized
if os.getenv('INVALID_GROUPS'):
    response['groups'].pop()
pathlib.Path(args[args.index('--output-last-message') + 1]).write_text(json.dumps(response))
print(json.dumps({{'type':'item.completed','item':{{'text':'do not log event content'}}}}))
print(json.dumps({{'type':'turn.completed','usage':{{'input_tokens':100,'cached_input_tokens':30,'output_tokens':20,'reasoning_output_tokens':4}}}}))
""")
        runner.chmod(0o700)

    def cli(self, *args):
        return subprocess.run(
            [sys.executable, ROOT / "prompt_library.py", "--library", self.library, *args],
            cwd=ROOT, env=self.env, text=True, capture_output=True,
        )

    def refresh(self, *options):
        return self.cli("refresh", "examples/demo.jsonl", "--skills", "examples/skills", *options)

    def test_group_retrieve_and_skip_unchanged(self):
        result = self.refresh()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.library.stat().st_mode & 0o777, 0o600)
        self.assertIn("Documentation review", self.cli("list").stdout)
        response = self.cli("search", "documentation review setup", "--examples", "2")
        group = json.loads(response.stdout)[0]
        self.assertEqual(group["skills"], ["doc-review"])
        self.assertEqual(len(group["examples"]), 2)
        self.assertEqual(len(group["examples"][1]["sources"]), 1)
        self.assertEqual(group["prompt_count"], 2)
        self.assertEqual(group["evidence"]["sources"], {"unknown": 2})
        self.assertIn("documentation", group["match"]["snippet"].lower())
        run = json.loads(self.cli("usage").stdout)[0]
        self.assertEqual(run["tokens"]["uncached_input_tokens"], 70)
        self.assertEqual(run["status"], "completed")
        usage_file = self.library.with_suffix(".json.runs.jsonl")
        self.assertEqual(usage_file.stat().st_mode & 0o777, 0o600)
        self.assertNotIn("do not log event content", usage_file.read_text())
        self.assertEqual(json.loads(self.cli("search", "zzzzinvalid").stdout), [])
        self.assertEqual(json.loads(self.cli("search", "what is the capital of Japan").stdout), [])
        self.assertIn("Library is current", self.refresh().stderr)
        self.assertEqual((self.directory / "calls").read_text(), "called\n")

    def test_template_match_breaks_tie_with_example_only_match(self):
        self.library.write_text(json.dumps({"groups": [
            {"title": "Publish upstream PRs", "when": "Submit a code patch",
             "template": "Publish {{patch}}", "skills": [], "keywords": [],
             "prompts": [{"text": "Pick upstream repositories"}]},
            {"title": "Rank repositories", "when": "Compare repositories",
             "template": "Rank {{repositories}} by fit", "skills": [], "keywords": [],
             "prompts": [{"text": "Prioritize targets"}]},
        ]}))
        result = self.cli("search", "pick upstream repositories", "--limit", "1")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(result.stdout)[0]["title"], "Rank repositories")

    def test_invalid_partition_preserves_library(self):
        self.assertEqual(self.refresh().returncode, 0)
        original = self.library.read_bytes()
        self.env["INVALID_GROUPS"] = "1"
        result = self.refresh("--model", "fixture-override")
        self.assertEqual(result.returncode, 1)
        self.assertIn("exactly one group", result.stderr)
        self.assertEqual(self.library.read_bytes(), original)

    def test_project_backfill_defaults_to_its_own_archive(self):
        from prompt_library_backfill import archive_path

        full = archive_path(self.library, "2026-11", None)
        first = self.directory / "workspace-one" / "sample"
        second = self.directory / "workspace-two" / "sample"
        self.assertEqual(full.name, "library-2026-11.json")
        self.assertNotEqual(archive_path(self.library, "2026-11", first), full)
        self.assertNotEqual(archive_path(self.library, "2026-11", first),
                            archive_path(self.library, "2026-11", second))

    def test_backfill_filters_resumes_and_redacts(self):
        directory = self.directory / "sessions"
        directory.mkdir()
        self.env["BACKFILL"] = "1"
        sentinel = "gh" + "p_" + "Synthetic" * 4
        self.env["VERIFY_REDACTION"] = sentinel
        credential_prompt = f"Review setup credentials: {sentinel}"
        project = str(self.directory / "project")

        def session(name, origin, rows, cwd=project):
            payload = {"source": origin, "id": name, "cwd": cwd}
            values = [{"type": "session_meta", "payload": payload}]
            for date, text in rows:
                values.append({"type": "event_msg", "timestamp": date,
                               "payload": {"type": "user_message", "message": text}})
            (directory / f"{name}.jsonl").write_text("\n".join(map(json.dumps, values)) + "\n")

        november = "2026-11-15T03:00:00Z"
        session("main", "cli", [(november, credential_prompt), (november, "extract meeting actions"),
                               ("2026-11-30T18:30:00Z", "outside upper local boundary"),
                               ("2026-10-31T18:30:00Z", "inside lower local boundary")])
        session("another", "vscode", [(november, credential_prompt)])
        session("spawned", {"subagent": {"thread_spawn": {}}},
                [(november, credential_prompt), (november, "generated only")])
        session("script", "exec", [(november, "scripted only")])
        session("nearby", "cli", [(november, "different project")], project + "-neighbor")
        arguments = ("backfill", str(directory), "--month", "2026-11", "--timezone", "Asia/Kolkata",
                     "--project", project, "--batch-size", "2", "--source", "all",
                     "--model", "fixture", "--reasoning-effort", "medium", "--skills", "examples/skills")
        self.env["FAIL_BATCH"] = "3"
        failed = self.cli(*arguments)
        self.assertEqual(failed.returncode, 1, failed.stderr)
        self.assertFalse(self.library.exists())
        self.assertEqual((self.directory / "calls").read_text().count("called"), 3)

        del self.env["FAIL_BATCH"]
        complete = self.cli(*arguments)
        self.assertEqual(complete.returncode, 0, complete.stderr)
        self.assertEqual((self.directory / "calls").read_text().count("called"), 5)
        groups = json.loads(self.library.read_text())["groups"]
        prompts = [prompt for group in groups for prompt in group["prompts"]]
        self.assertEqual({prompt["text"] for prompt in prompts}, {credential_prompt, "extract meeting actions",
                         "inside lower local boundary", "generated only", "scripted only"})
        secret = next(prompt for prompt in prompts if prompt["text"] == credential_prompt)
        self.assertEqual(sorted(source["origin"] for source in secret["sources"]), ["human", "human", "spawned"])
        runs = json.loads(self.cli("usage").stdout)
        self.assertEqual([run["status"] for run in runs], ["completed", "failed"])
        self.assertEqual(runs[0]["tokens"]["output_tokens"], 40)
        self.assertEqual((self.directory / "calls").read_text().count("called"), 5)
        self.assertIn("Archive is current.", self.cli(*arguments).stderr)

    def test_default_separates_automated_sources_and_examples_span_sessions(self):
        from prompt_library_sources import collect, evidence, examples_for

        def write(name, source):
            out = self.directory / f"{name}.jsonl"
            rows = [{"type": "session_meta", "payload": {"id": name, "source": source}}]
            if name == "worker":
                rows.append({"type": "session_meta", "payload": {"id": "one", "source": "cli"}})
            rows.extend({"payload": {"role": "user", "content": text}} for text in ("same", name))
            out.write_text("\n".join(map(json.dumps, rows)) + "\n")
            return out

        paths = [write("one", "cli"), write("two", "vscode"), write("worker", {"subagent": {}})]
        all_sources = collect(paths)
        worker = next(prompt for prompt in all_sources if prompt["text"] == "worker")
        self.assertEqual(worker["sources"][0]["origin"], "spawned")
        self.assertEqual(worker["sources"][0]["session_id"], "worker")
        prompts = collect(paths, origins={"human", "unknown"})
        self.assertEqual(evidence(prompts), {"distinct_prompts": 3, "occurrences": 4,
                                            "human_sessions": 2, "sources": {"human": 4}})
        same = next(prompt for prompt in prompts if prompt["text"] == "same")
        self.assertEqual(len(same["sources"]), 2)
        one, two = (next(prompt for prompt in prompts if prompt["text"] == name) for name in ("one", "two"))
        chosen = examples_for([one, same, two], 2)
        self.assertEqual([prompt["text"] for prompt in chosen], ["one", "same"])
        self.assertEqual([prompt["representative_source"]["session_id"] for prompt in chosen], ["one", "two"])


if __name__ == "__main__":
    unittest.main()
