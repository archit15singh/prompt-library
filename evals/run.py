"""Evaluate live Codex curation and local retrieval on labeled synthetic data."""

import argparse
from collections import Counter, defaultdict
from itertools import combinations
from math import ceil
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import time

if __package__:
    from . import consolidation
else:
    import consolidation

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


def build_fixture(directory, model, effort=None, backfill=False, cases=CASES, skills=SKILLS):
    sessions = directory / "sessions"
    sessions.mkdir()
    catalog = directory / "skills"
    catalog.mkdir()
    library = directory / "library.json"
    # Use independent human sessions so we can check provenance and example diversity.
    index = 0
    for offset in range(max(map(len, cases.values()))):
        for prompts in cases.values():
            if offset >= len(prompts):
                continue
            index += 1
            rows = [
                {"type": "session_meta", "payload": {"source": "cli", "id": f"fixture-{index}"}},
                {"type": "event_msg", "timestamp": "2026-11-15T00:00:00Z",
                 "payload": {"type": "user_message", "message": prompts[offset]}},
            ]
            (sessions / f"session-{index:02}.jsonl").write_text(
                "".join(json.dumps(row) + "\n" for row in rows), encoding="utf-8",
            )
    for name, description in skills.values():
        skill = catalog / name / "SKILL.md"
        skill.parent.mkdir(parents=True)
        skill.write_text(f"---\nname: {name}\ndescription: {description}\n---\n", encoding="utf-8")
    operation = ["backfill", "--month", "2026-11", "--batch-size", "7"] if backfill else ["refresh"]
    cli(library, operation[0], str(sessions), "--skills", str(catalog), *operation[1:],
        *(["--model", model] if model else []), *(["--reasoning-effort", effort] if effort else []))
    return library


def precision_recall(expected, actual):
    shared = len(expected & actual)
    return {
        "precision": shared / len(actual) if actual else float(not expected),
        "recall": shared / len(expected) if expected else 1.0,
    }


def family_metrics(groups, labels, expected_families):
    expected, actual = defaultdict(list), defaultdict(list)
    correct_visibility = 0
    for group in groups:
        for prompt in group["prompts"]:
            text = prompt["text"]
            expected_family = expected_families[labels[text]]
            if expected_family:
                expected[expected_family].append(text)
            if group["family"]:
                actual[group["family"]].append(text)
            correct_visibility += bool(group["family"]) == bool(expected_family)
    return {
        **precision_recall(pairs(expected.values()), pairs(actual.values())),
        "correct_retrieval_visibility": correct_visibility,
    }


def retrieval(library, labels, queries):
    query_results, timings = [], []
    for label, texts in queries.items():
        for query in texts:
            started = time.monotonic()
            hits = json.loads(cli(library, "search", query, "--limit", "3", "--examples", str(len(labels))))
            timings.append(time.monotonic() - started)
            found = [sorted({labels[item["text"]] for item in hit["examples"]}) for hit in hits]
            rank = next((index for index, members in enumerate(found, 1) if members == [label]), None)
            families = [hit["family"] for hit in hits if hit.get("family")]
            query_results.append({
                "query": query, "expected": label, "actual": found[0] if found else [],
                "rank": rank, "top_3": found, "passed": rank == 1 if label else not hits,
                "duplicate_families": len(families) - len(set(families)),
            })
    positives = [query for query in query_results if query["expected"] is not None]
    negatives = [query for query in query_results if query["expected"] is None]
    return {
        "top_1": sum(item["passed"] for item in query_results),
        "query_count": len(query_results),
        "in_scope_top_1": sum(item["rank"] == 1 for item in positives),
        "in_scope_recall_at_3": sum(item["rank"] is not None for item in positives) / len(positives),
        "in_scope_mrr_at_3": sum(1 / item["rank"] if item["rank"] else 0 for item in positives) / len(positives),
        "correct_abstentions": sum(item["passed"] for item in negatives),
        "out_of_scope_count": len(negatives),
        "duplicate_families": sum(item["duplicate_families"] for item in query_results),
        "query_p95_ms_including_cli_startup": round(sorted(timings)[ceil(len(timings) * .95) - 1] * 1000, 1),
        "queries": query_results,
    }


def evaluate(model, effort=None, backfill=False, suite="standard"):
    cases, skills, queries = CASES, SKILLS, QUERIES
    if suite == "consolidation":
        cases, skills, queries = consolidation.CASES, consolidation.SKILLS, consolidation.QUERIES
    with tempfile.TemporaryDirectory(prefix="prompt-library-eval-") as temporary:
        started = time.monotonic()
        library = build_fixture(Path(temporary), model, effort, backfill, cases, skills)
        seconds = round(time.monotonic() - started, 1)
        labels = {prompt: label for label, prompts in cases.items() for prompt in prompts}
        groups = json.loads(library.read_text(encoding="utf-8"))["groups"]
        members = [[prompt["text"] for prompt in group["prompts"]] for group in groups]
        originals = Counter(prompt for texts in members for prompt in texts)
        if originals != Counter(labels.keys()):
            raise RuntimeError("Expected each fixture original exactly once")
        clustering = precision_recall(pairs(cases.values()), pairs(members))
        linked, placeholders = set(), set()
        representative_groups, diverse_groups = 0, 0
        for group, texts in zip(groups, members):
            intents = {labels[text] for text in texts}
            for label, (skill, _) in skills.items():
                if intents == {label}:
                    if skill in group["skills"]:
                        linked.add(label)
                    if "{{" in group["template"] and "}}" in group["template"]:
                        placeholders.add(label)
            if "representative_ids" in group:
                prompts_by_id = {p["id"]: p for p in group["prompts"]}
                representatives = group["representative_ids"]
                if (1 <= len(representatives) <= 3 and len(set(representatives)) == len(representatives)
                        and set(representatives) <= prompts_by_id.keys()):
                    representative_groups += 1
                    session_ids = {source["session_id"] for key in representatives
                                   for source in prompts_by_id[key]["sources"] if source["origin"] == "human"}
                    diverse_groups += len(session_ids) == len(representatives)
        report = {
            "suite": suite, "prompts": len(labels), "groups": len(groups),
            "originals_preserved": sum(originals.values()),
            "pair_precision": clustering["precision"], "pair_recall": clustering["recall"],
            "correct_skill_links": len(linked),
            "recurring_templates_with_placeholders": len(placeholders),
            "recurring_intents": len(skills),
            "representative_groups": representative_groups if not backfill else None,
            "representative_groups_with_distinct_human_sessions": diverse_groups if not backfill else None,
            "seconds": seconds,
            "usage": [{key: run[key] for key in ("operation", "model", "reasoning_effort", "tokens")}
                      for run in json.loads(cli(library, "usage"))],
            **retrieval(library, labels, queries),
        }
        if suite == "consolidation":
            report["family"] = family_metrics(groups, labels, consolidation.FAMILIES)
        return report


def checks(report):
    """Fixture regression floors. Live model outputs can vary across runs."""
    result = {
        "cluster_precision_at_least_80_percent": report["pair_precision"] >= .8,
        "cluster_recall_at_least_80_percent": report["pair_recall"] >= .8,
        "top_1_at_least_80_percent": report["top_1"] / report["query_count"] >= .8,
        "in_scope_recall_at_3_at_least_85_percent": report["in_scope_recall_at_3"] >= .85,
        "abstention_at_least_75_percent": report["correct_abstentions"] / report["out_of_scope_count"] >= .75,
        "no_duplicate_families": report["duplicate_families"] == 0,
        "skill_links_on_most_recurring_intents":
            report["correct_skill_links"] >= ceil(report["recurring_intents"] * .75),
        "placeholders_on_most_recurring_intents":
            report["recurring_templates_with_placeholders"] >= ceil(report["recurring_intents"] * .75),
    }
    if report["representative_groups"] is not None:
        result["valid_representatives_in_every_group"] = report["representative_groups"] == report["groups"]
        result["diverse_representatives_in_every_group"] = (
            report["representative_groups_with_distinct_human_sessions"] == report["groups"]
        )
    if "family" in report:
        family = report["family"]
        result["family_precision_at_least_90_percent"] = family["precision"] >= .9
        result["family_recall_at_least_90_percent"] = family["recall"] >= .9
        result["browse_only_classification"] = family["correct_retrieval_visibility"] == report["prompts"]
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model")
    parser.add_argument("--reasoning-effort")
    parser.add_argument("--backfill", action="store_true")
    parser.add_argument("--suite", choices=("standard", "consolidation"), default="standard")
    parser.add_argument("--check", action="store_true", help="exit 1 when a regression check fails")
    args = parser.parse_args()
    if args.backfill and args.suite == "consolidation":
        parser.error("the consolidation suite requires refresh workflow families")
    report = evaluate(args.model, args.reasoning_effort, args.backfill, args.suite)
    report["checks"] = checks(report)
    print(json.dumps(report, indent=2))
    sys.exit(int(args.check and not all(report["checks"].values())))
