"""Evaluate live Codex curation and local retrieval on labeled synthetic data."""

import argparse
from itertools import combinations
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import time

ROOT = Path(__file__).resolve().parents[1]
CASES = {
    "documentation": [
        "Review the README patch for commands that fail on a clean setup. Cite each finding.",
        "Check whether the installation guide actually works. Lead with broken steps and file lines.",
        "For the onboarding docs review, please include reproducible commands for each setup error.",
    ],
    "meetings": [
        "Extract decisions and action items from this meeting, with each owner's deadline.",
        "Summarize the call into agreed decisions and follow-ups, with an owner and due date.",
        "Turn these meeting notes into decisions, people responsible, and dates. Flag unknowns.",
    ],
    "worker": [
        "Resume the stalled background worker. Confirm the exact session ID before sending input.",
        "Find the suspended coding agent and continue that specific session.",
        "Before restarting the worker, check if its existing session is still alive.",
    ],
    "release": [
        "Draft release notes from these merged PRs, grouped by user-facing changes and fixes.",
        "Write the changelog for this version. Separate new features, bug fixes, and breaking changes.",
        "Summarize what's shipping in these commits for the release announcement.",
    ],
    "basil": ["Suggest a watering schedule for potted basil."],
    "haiku": ["Write a haiku about a winter sunrise."],
}
SKILLS = {
    "documentation": ("doc-review", "Review README and installation instructions for setup errors."),
    "meetings": ("meeting-actions", "Extract decisions and action items with owners and dates."),
    "worker": ("worker-recovery", "Verify exact background agent identity and resume it safely."),
    "release": ("release-notes", "Summarize merged changes for a changelog or release announcement."),
}
QUERIES = {
    "documentation": ["audit onboarding installation instructions", "find broken README setup commands"],
    "meetings": ["pull decisions and owners from a call", "extract meeting follow-up deadlines"],
    "worker": ["recover a stalled agent session", "continue a suspended background worker"],
    "release": ["prepare a changelog from merged pull requests", "write user-facing release notes"],
    None: ["what is the orbital period of Neptune", "calculate currency conversion for Japanese yen"],
}


def cli(library, *args):
    command = [sys.executable, str(ROOT / "prompt_library.py"), "--library", str(library), *args]
    result = subprocess.run(command, text=True, capture_output=True)
    if result.returncode:
        raise RuntimeError(result.stderr.strip())
    return result.stdout


def pairs(groups):
    return {frozenset(pair) for group in groups for pair in combinations(group, 2)}


def build_fixture(directory, model, effort=None, backfill=False):
    session = directory / "session.jsonl"
    catalog = directory / "skills"
    library = directory / "library.json"
    with session.open("w", encoding="utf-8") as stream:
        # Interleave intents so adjacency cannot stand in for clustering.
        for index in range(max(map(len, CASES.values()))):
            for prompts in CASES.values():
                if index < len(prompts):
                    row = {"type": "event_msg", "timestamp": "2026-11-15T00:00:00Z",
                           "payload": {"type": "user_message", "message": prompts[index]}}
                    stream.write(json.dumps(row) + "\n")
    for name, description in SKILLS.values():
        skill = catalog / name / "SKILL.md"
        skill.parent.mkdir(parents=True)
        skill.write_text(f"---\nname: {name}\ndescription: {description}\n---\n", encoding="utf-8")
    operation = ["backfill", "--month", "2026-11", "--batch-size", "7"] if backfill else ["refresh"]
    # Positional paths precede flags because the CLI supports multiple input paths.
    cli(library, operation[0], str(session), "--skills", str(catalog), *operation[1:],
        *(["--model", model] if model else []), *(["--reasoning-effort", effort] if effort else []))
    return library


def evaluate(model, effort=None, backfill=False):
    started = time.monotonic()
    with tempfile.TemporaryDirectory(prefix="prompt-library-eval-") as temporary:
        directory = Path(temporary)
        library = build_fixture(directory, model, effort, backfill)
        labels = {prompt: label for label, prompts in CASES.items() for prompt in prompts}
        groups = json.loads(library.read_text(encoding="utf-8"))["groups"]
        expected = pairs(CASES.values())
        actual = pairs([[prompt["text"] for prompt in group["prompts"]] for group in groups])
        assigned = [prompt["text"] for group in groups for prompt in group["prompts"]]
        assert len(assigned) == len(labels) and set(assigned) == set(labels), "Incomplete fixture coverage"
        shared = len(expected & actual)
        query_results = []
        for label, queries in QUERIES.items():
            for query in queries:
                hits = json.loads(cli(library, "search", query, "--limit", "1", "--examples", "14"))
                found = sorted({labels[item["text"]] for hit in hits for item in hit["examples"]})
                query_results.append({"query": query, "expected": label, "actual": found,
                                      "passed": found == ([label] if label else [])})
        linked = set()
        placeholders = set()
        for group in groups:
            members = {labels[item["text"]] for item in group["prompts"]}
            for label, (skill, _) in SKILLS.items():
                if members == {label}:
                    if skill in group["skills"]:
                        linked.add(label)
                    if "{{" in group["template"] and "}}" in group["template"]:
                        placeholders.add(label)
        return {
            "prompts": len(labels),
            "groups": len(groups),
            "pair_precision": shared / len(actual) if actual else 0,
            "pair_recall": shared / len(expected),
            "top_1": sum(item["passed"] for item in query_results),
            "query_count": len(query_results),
            "correct_skill_links": len(linked),
            "recurring_templates_with_placeholders": len(placeholders),
            "recurring_intents": len(SKILLS),
            "seconds": round(time.monotonic() - started, 1),
            "usage": [{key: run[key] for key in ("operation", "model", "reasoning_effort", "tokens")}
                      for run in json.loads(cli(library, "usage"))],
            "queries": query_results,
        }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model")
    parser.add_argument("--reasoning-effort")
    parser.add_argument("--backfill", action="store_true")
    args = parser.parse_args()
    print(json.dumps(evaluate(args.model, args.reasoning_effort, args.backfill), indent=2))
