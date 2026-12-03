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
import json, os, pathlib, sys, time
args = sys.argv
assert '--ephemeral' in args and '--ignore-user-config' in args
assert args[args.index('--sandbox') + 1] == 'read-only'
request = json.loads(sys.stdin.read().splitlines()[-1])
schema = json.loads(pathlib.Path(args[args.index('--output-schema') + 1]).read_text())
with open({str(self.directory / 'calls')!r}, 'a') as log:
    log.write('called\\n')
if os.getenv('DELAY_MODEL'):
    time.sleep(0.4)
if os.getenv('FAIL_MODEL'):
    sys.exit(75)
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
    assert 'previous_families' in request
    for group in response['groups']:
        group['family'] = group['title']
        group['representative_ids'] = group['prompt_ids'][:2]
if os.getenv('VERIFY_REDACTION'):
    serialized = json.dumps(request)
    assert os.environ['VERIFY_REDACTION'] not in serialized
    if 'examples' in request or any('credentials' in p['text'] for p in request.get('prompts', [])):
        assert '[REDACTED]' in serialized
if os.getenv('INVALID_GROUPS'):
    response['groups'].pop()
if os.getenv('INVALID_REPRESENTATIVES'):
    assert request['previous_families'][0] == 'Documentation review'
    response['groups'][0]['representative_ids'] = ['1']
pathlib.Path(args[args.index('--output-last-message') + 1]).write_text(json.dumps(response))
print(json.dumps({{'type':'item.completed','item':{{'text':'do not log event content'}}}}))
print(json.dumps({{'type':'turn.completed','usage':{{'input_tokens':100,'cached_input_tokens':30,'output_tokens':20,'reasoning_output_tokens':4}}}}))
""")
        runner.chmod(0o700)

    def command(self, *args):
        return [sys.executable, ROOT / "prompt_library.py", "--library", self.library, *args]

    def cli(self, *args):
        return subprocess.run(self.command(*args), cwd=ROOT, env=self.env, text=True,
                              capture_output=True, timeout=15)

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

    def test_search_returns_one_relevant_variant_per_family_and_hides_one_offs(self):
        common = {"family": "Manage a goal-driven session", "skills": [], "keywords": []}
        groups = [
            {**common, "title": "Start a goal loop", "when": "Start or update an active loop",
             "template": "Start a loop for {{goal}}", "prompts": [{"text": "Set up my loop"}]},
            {**common, "title": "Pause and hand off a goal loop", "when": "Leave a handoff when paused",
             "template": "Pause the loop and write a handoff", "prompts": [{"text": "Save loop state"}]},
            {**common, "family": "", "title": "Use bullets", "when": "Change formatting",
             "template": "Use bullets", "prompts": [{"text": "Use bullets"}]},
            {**common, "family": "Repository contribution", "title": "Manage a PR queue",
             "when": "Plan contributions", "template": "Prioritize PRs in the goal loop",
             "prompts": [{"text": "Review the PR queue"}]},
        ]
        self.library.write_text(json.dumps({"groups": groups}))
        hits = json.loads(self.cli("search", "pause this loop and leave a handoff").stdout)
        self.assertEqual([item["title"] for item in hits], ["Pause and hand off a goal loop"])
        loop_hits = json.loads(self.cli("search", "loop").stdout)
        self.assertEqual(sum(item["family"] == common["family"] for item in loop_hits), 1)
        activate = json.loads(self.cli("search", "start or update the active goal loop").stdout)
        self.assertEqual([item["title"] for item in activate], ["Start a goal loop"])
        self.assertEqual(json.loads(self.cli("search", "Use bullets").stdout), [])
        self.assertEqual(json.loads(self.cli("search", "solar battery loop sizing").stdout), [])
        self.assertIn("Use bullets", self.cli("list").stdout)

    def test_invalid_partition_preserves_library(self):
        self.assertEqual(self.refresh().returncode, 0)
        original = self.library.read_bytes()
        self.env["INVALID_GROUPS"] = "1"
        result = self.refresh("--model", "fixture-override")
        self.assertEqual(result.returncode, 1)
        self.assertIn("exactly one group", result.stderr)
        self.assertEqual(self.library.read_bytes(), original)

    def test_invalid_representatives_preserve_library(self):
        self.assertEqual(self.refresh().returncode, 0)
        original = self.library.read_bytes()
        self.env["INVALID_REPRESENTATIVES"] = "1"
        result = self.refresh("--model", "fixture-override")
        self.assertEqual(result.returncode, 1)
        self.assertIn("invalid representative prompts", result.stderr)
        self.assertEqual(self.library.read_bytes(), original)

    def test_concurrent_refreshes_use_one_model_call(self):
        self.env["DELAY_MODEL"] = "1"
        command = self.command("refresh", "examples/demo.jsonl", "--skills", "examples/skills")
        options = dict(cwd=ROOT, env=self.env, text=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        with subprocess.Popen(command, **options) as first, subprocess.Popen(command, **options) as second:
            try:
                _, first_log = first.communicate(timeout=10)
                _, second_log = second.communicate(timeout=10)
            finally:
                for process in (first, second):
                    if process.poll() is None:
                        process.kill()
        self.assertEqual([first.returncode, second.returncode], [0, 0], first_log + second_log)
        self.assertEqual((self.directory / "calls").read_text(), "called\n")
        self.assertIn("Library is current", first_log + second_log)
        self.assertEqual(len(json.loads(self.library.read_text())["groups"]), 2)

    def test_model_process_failure_keeps_the_library_and_allows_retry(self):
        self.assertEqual(self.refresh().returncode, 0)
        original = self.library.read_bytes()
        self.env["FAIL_MODEL"] = "1"
        result = self.refresh("--model", "changed-model")
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertIn("exit 75", result.stderr)
        self.assertEqual(self.library.read_bytes(), original)
        del self.env["FAIL_MODEL"]
        self.assertEqual(self.refresh("--model", "changed-model").returncode, 0)
        runs = json.loads(self.cli("usage").stdout)
        self.assertEqual([run["status"] for run in runs], ["completed", "failed", "completed"])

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
