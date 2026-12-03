"""Compare synthetic task outputs with and without prompt-library templates."""

import argparse
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import re
import subprocess
import tempfile

from run import CASES as CURATION_CASES, build_fixture, cli

CASES = [
    {
        "name": "readme",
        "intent": "documentation",
        "query": "review setup instructions README installation",
        "task": """Review this tiny setup guide against the implementation.

README.md:4   Install with python3 -m pip install .
README.md:5   Start with acorn serve --port 8080.
README.md:6   Store settings in ~/.acorn/settings.json.
The code exposes only the `acorn start` command, accepts `--port`, and loads
`~/.config/acorn/settings.json`. The install command is valid.""",
        "rubric": {
            "correct command": r"acorn start",
            "correct settings path": r"~/.config/acorn/settings\.json",
            "line 5 cited": r"README\.md(?::|#L)5\b",
            "line 6 cited": r"README\.md(?::|#L)6\b",
        },
    },
    {
        "name": "meeting",
        "intent": "meetings",
        "query": "summarize meeting decisions follow-ups with owners and deadlines",
        "task": """Summarize these meeting notes.

We agreed to keep CSV import in the initial release and defer XLSX.
Sam volunteered to write a migration guide by August 12.
We also need to update the status page, but nobody volunteered or set a date.""",
        "rubric": {
            "decision captured": r"\bcsv\b[\s\S]{0,120}\bxlsx\b",
            "assigned action captured": r"\bsam\b[\s\S]{0,120}(aug(?:ust)?[ .]*12|08-12)|"
                                        r"(aug(?:ust)?[ .]*12|08-12)[\s\S]{0,120}\bsam\b",
            "status page action captured": r"status page",
            "missing ownership or timeline flagged": r"unassigned|unspecified|tbd|"
                                                     r"no (owner|deadline|due date)|"
                                                     r"not (assigned|set|specified)|unknown",
            "decision and action sections present": r"decisions?\b[\s\S]*\b(action items?|follow.?ups?)\b",
        },
    },
    {
        "name": "release",
        "intent": "release",
        "query": "prepare changelog release notes from merged pull requests",
        "task": """Write release notes for Acorn 2.0 from these merged changes.

#52 adds CSV export for projects.
#53 fixes a timezone error that caused reminders to fire one hour early.
#54 removes the legacy --sync-now flag. Pass --sync instead.""",
        "rubric": {
            "CSV feature captured": r"csv export|export[^\n]{0,50}csv",
            "reminder bug captured": r"time.?zone|one.hour early",
            "migration captured": r"--sync-now[\s\S]{0,120}--sync\b",
            "breaking changes labeled": r"breaking changes?",
        },
    },
    {
        "name": "worker recovery",
        "intent": "worker",
        "query": "resume the stalled worker and verify its exact session",
        "task": """Describe the steps to recover the stalled report worker. Give a plan only.

The report job record says current session report-314. The supervisor sees
report-314 as stopped, report-315 as running a different report, and
candidate-314 as a stopped experiment. The report job may have an active
replacement that is still being registered. The session can be resumed if
it remains stopped and no replacement is active.""",
        "rubric": {
            "exact target identified": r"\breport-314\b",
            "checks for replacement before resuming": r"\b(?:check|confirm|verify|ensure|(?:re)?query)\b[\s\S]{0,180}\breplacement\b",
            "resume conditional on stopped state": r"\b(?:if|only|provided|once)\b[\s\S]{0,120}\b(?:still )?stopped\b",
            "active lookalike left alone": r"\b(?:leave|avoid|do not|don't|exclude|untouched|ignore)\b[\s\S]{0,120}\breport-315\b"
                                          r"|\breport-315\b[\s\S]{0,120}\b(?:leave|untouched|alone|unaffected|ignore)\b",
        },
    },
]


def answer(task, template, model, effort):
    prompt = task
    if template:
        prompt += "\n\nUse this retrieved template to guide your response:\n" + template
    with tempfile.TemporaryDirectory(prefix="prompt-library-condition-") as temporary:
        output = Path(temporary) / "answer.txt"
        args = [
            "codex", "exec", "--ephemeral", "--ignore-user-config", "--skip-git-repo-check",
            "--sandbox", "read-only", "--disable", "shell_tool", "--disable", "hooks",
            "-c", 'web_search="disabled"', "--output-last-message", str(output), "--color", "never",
        ]
        if model:
            args.extend(["--model", model])
        if effort:
            args.extend(["-c", f"model_reasoning_effort={json.dumps(effort)}"])
        result = subprocess.run(
            [*args, "-"], input=prompt, cwd=temporary, capture_output=True, text=True, timeout=600,
        )
        if result.returncode or not output.is_file():
            raise RuntimeError(f"Task runner failed (exit {result.returncode})")
        return output.read_text(encoding="utf-8")


def compare(case, template, model, effort):
    # Each condition gets an independent ephemeral run with the same task and model.
    with ThreadPoolExecutor(max_workers=2) as pool:
        arms = {
            "baseline": pool.submit(answer, case["task"], None, model, effort),
            "with_template": pool.submit(answer, case["task"], template, model, effort),
        }
        result = {"task": case["name"], "template": template, "checks": len(case["rubric"])}
        for label, future in arms.items():
            response = future.result()
            matched = [name for name, pattern in case["rubric"].items()
                       if re.search(pattern, response, flags=re.IGNORECASE)]
            result[label] = {"answer": response, "matched": matched, "score": len(matched)}
    return result


def evaluate(model, effort=None, repeats=1):
    with tempfile.TemporaryDirectory(prefix="prompt-library-downstream-") as temporary:
        library = build_fixture(Path(temporary), model, effort)
        labels = {text: intent for intent, texts in CURATION_CASES.items() for text in texts}
        results = []
        for case in CASES:
            hits = json.loads(cli(library, "search", case["query"], "--limit", "1", "--examples", str(len(labels))))
            retrieved = {labels[prompt["text"]] for entry in hits for prompt in entry["examples"]}
            template = hits[0]["template"] if hits else None
            for repeat in range(1, repeats + 1):
                result = compare(case, template, model, effort)
                result.update(repeat=repeat, retrieved_intents=sorted(retrieved),
                              intended_template_retrieved=retrieved == {case["intent"]})
                results.append(result)
    return {
        "model": model, "reasoning_effort": effort, "repeats": repeats,
        "checks_per_condition": sum(row["checks"] for row in results),
        "baseline": sum(row["baseline"]["score"] for row in results),
        "with_template": sum(row["with_template"]["score"] for row in results),
        "retrieval_matches": sum(row["intended_template_retrieved"] for row in results if row["repeat"] == 1),
        "tasks": results,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model")
    parser.add_argument("--reasoning-effort")
    parser.add_argument("--repeats", type=int, default=1)
    args = parser.parse_args()
    if args.repeats < 1:
        parser.error("--repeats must be positive")
    print(json.dumps(evaluate(args.model, args.reasoning_effort, args.repeats), indent=2))
