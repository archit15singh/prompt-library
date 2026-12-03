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
assert len(request['prompts']) == 4
assert 'doc-review' in request['skills']
with open({str(self.directory / 'calls')!r}, 'a') as log:
    log.write('called\\n')
response = {GROUPS!r}
if os.getenv('INVALID_GROUPS'):
    response['groups'].pop()
pathlib.Path(args[args.index('--output-last-message') + 1]).write_text(json.dumps(response))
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
        self.assertEqual(json.loads(self.cli("search", "zzzzinvalid").stdout), [])
        self.assertEqual(json.loads(self.cli("search", "what is the capital of Japan").stdout), [])
        self.assertIn("Library is current", self.refresh().stderr)
        self.assertEqual((self.directory / "calls").read_text(), "called\n")

    def test_invalid_partition_preserves_library(self):
        self.assertEqual(self.refresh().returncode, 0)
        original = self.library.read_bytes()
        self.env["INVALID_GROUPS"] = "1"
        result = self.refresh("--model", "fixture-override")
        self.assertEqual(result.returncode, 1)
        self.assertIn("exactly one group", result.stderr)
        self.assertEqual(self.library.read_bytes(), original)


if __name__ == "__main__":
    unittest.main()
