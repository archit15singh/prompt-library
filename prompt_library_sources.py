"""Read Codex prompt records and preserve their source metadata."""

from collections import Counter
from datetime import datetime, timezone
import json
from pathlib import Path
import re
import sys

HUMAN_SOURCES = {"cli", "vscode", "app", "desktop", "web", "work"}
ORIGINS = ("human", "spawned", "scripted", "unknown")
WRAPPER_PREFIXES = (
    "# AGENTS.md instructions", "<codex_internal_context", "<subagent_notification>",
    "<collaboration_mode", "<environment_context",
)
FULL_WRAPPER = re.compile(
    r"^<(environment_context|codex_internal_context|subagent_notification|collaboration_mode)\b[^>]*>"
    r"[\s\S]*?</\1\s*>\s*$"
)


def records(path):
    with path.open(encoding="utf-8") as stream:
        if path.suffix == ".jsonl":
            for number, line in enumerate(stream, 1):
                try:
                    yield number, json.loads(line)
                except json.JSONDecodeError:
                    print(f"Skipping invalid JSON in {path.name}:{number}", file=sys.stderr)
        else:
            data = json.load(stream)
            if isinstance(data, dict):
                data = data.get("messages", data.get("items", [data]))
            if not isinstance(data, list):
                raise ValueError(f"Expected a message array in {path.name}")
            yield from enumerate(data, 1)


def origin(meta):
    source = meta.get("source")
    if meta.get("parent_thread_id") or (isinstance(source, dict) and "subagent" in source):
        return "spawned"
    if source == "exec" or meta.get("originator") in ("Claude Code", "codex_exec"):
        return "scripted"
    if isinstance(source, str) and source in HUMAN_SOURCES:
        return "human"
    return "unknown"


def timestamp(value):
    if not isinstance(value, str):
        return None
    try:
        moment = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    return moment if moment.tzinfo else moment.replace(tzinfo=timezone.utc)


def part_text(content):
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        return "\n\n".join(
            value for block in content if isinstance(block, dict)
            and block.get("type") in ("input_text", "text")
            and isinstance(value := block.get("text"), str)
            and not FULL_WRAPPER.fullmatch(value.strip())
            and not value.lstrip().startswith("# AGENTS.md instructions")
        )
    return None


def occurrences(path, origins=None, window=None, project=None):
    events, messages = [], []
    session, source_origin, cwd = None, "unknown", None
    seen_meta = False
    for number, row in records(path):
        if not isinstance(row, dict):
            continue
        payload = row.get("payload", row)
        if not isinstance(payload, dict):
            continue
        kind = row.get("type")
        if kind == "session_meta":
            # Spawned rollouts can replay a parent session_meta later in the file.
            if not seen_meta:
                seen_meta = True
                session = payload.get("id")
                source_origin = origin(payload)
                if origins is not None and source_origin not in origins:
                    return
            cwd = payload.get("cwd") or cwd
        elif kind == "turn_context":
            cwd = payload.get("cwd") or cwd
        moment = timestamp(row.get("timestamp") or payload.get("timestamp"))
        if window and (not moment or not window[0] <= moment < window[1]):
            continue
        directory = cwd if isinstance(cwd, str) and cwd else None
        if project and (not directory or not Path(directory).resolve().is_relative_to(project)):
            continue
        source = {"file": str(path), "record": number, "session_id": session if isinstance(session, str) and session else path.stem,
                  "project": directory, "timestamp": moment.isoformat() if moment else None,
                  "origin": source_origin}
        if kind == "event_msg" and payload.get("type") == "user_message":
            text, target = payload.get("message"), events
        elif payload.get("role") == "user":
            text, target = part_text(payload.get("content")), messages
        else:
            continue
        if isinstance(text, str) and text.strip() and not text.lstrip().startswith(WRAPPER_PREFIXES):
            target.append((source, text.strip()))
    if origins is not None and source_origin not in origins:
        return
    # Prefer the event copy while keeping repetitions within one representation.
    seen_events = Counter(text for _, text in events)
    for source, text in messages:
        if seen_events[text]:
            seen_events[text] -= 1
        else:
            events.append((source, text))
    yield from sorted(events, key=lambda item: item[0]["record"])


def user_messages(path):
    for source, text in occurrences(path):
        yield source["record"], text


def collect(roots, limit=None, origins=None, window=None, project=None):
    files = set()
    for root in roots:
        if not root.exists():
            raise ValueError(f"Input does not exist: {root}")
        candidates = root.rglob("*") if root.is_dir() else [root]
        files.update(path.resolve() for path in candidates
                     if path.suffix in (".json", ".jsonl") and path.is_file())
    prompts = {}
    for path in sorted(files, key=lambda p: (p.stat().st_mtime_ns, p), reverse=True):
        found = list(occurrences(path, origins, window, project))
        for source, text in reversed(found):
            if text not in prompts:
                if limit is not None and len(prompts) >= limit:
                    return list(prompts.values())
                prompts[text] = {"id": str(len(prompts) + 1), "text": text, "sources": []}
            prompts[text]["sources"].append(source)
    return list(prompts.values())


def evidence(prompts):
    sources = [item for prompt in prompts for item in prompt.get("sources", [])]
    by_origin = Counter(item.get("origin", "unknown") for item in sources)
    return {
        "distinct_prompts": len(prompts),
        "occurrences": len(sources),
        "human_sessions": len({item.get("session_id") or item["file"] for item in sources
                               if item.get("origin") == "human"}),
        "sources": dict(by_origin),
    }


def examples_for(prompts, limit):
    chosen, deferred, seen = [], [], set()
    for prompt in prompts:
        sources = prompt.get("sources", [])
        candidates = [item for item in sources if item.get("origin") == "human"] or sources
        fresh = next((source for source in candidates
                      if (source.get("session_id") or source.get("file")) not in seen), None)
        if fresh:
            chosen.append({**prompt, "representative_source": fresh})
            seen.add(fresh.get("session_id") or fresh.get("file"))
        else:
            deferred.append({**prompt, "representative_source": candidates[0]} if candidates else prompt)
    return (chosen + deferred)[:max(0, limit)]
