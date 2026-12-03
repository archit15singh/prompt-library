"""Private files, redacted model input, and Codex run accounting."""

from collections import Counter
from datetime import datetime, timezone
import fcntl
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import time
from uuid import uuid4


REDACTIONS = (
    (re.compile(r"(://)[^\s/@:]+:[^\s/@]+(@)"), r"\1[REDACTED]\2"),
    (re.compile(r"(?im)(-----BEGIN [A-Z ]*PRIVATE KEY-----)[\s\S]*?(-----END [A-Z ]*PRIVATE KEY-----|\Z)"), "[REDACTED PRIVATE KEY]"),
    (re.compile(r"(?i)(?:\bBearer\s+)[A-Z0-9._~+/=-]{12,}"), "Bearer [REDACTED]"),
    (re.compile(r"\b(?:sk-|gh[pousr]_|github_pat_|glpat-|xox[baprs]-|hf_|sb_secret_)[A-Za-z0-9_-]{16,}\b"), "[REDACTED]"),
    (re.compile(r"\b(?:AKIA|ASIA)[A-Z0-9]{16}\b|\bAIza[A-Za-z0-9_-]{35}\b"), "[REDACTED]"),
    (re.compile(r"\beyJ[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}\b"), "[REDACTED]"),
    (re.compile(r"(?i)(\b(?:password|passwd|api[_ -]?key|secret|token)\s*[:=]\s*)"
                r"(?!\s|\[REDACTED\])(?:\"[^\"\n]*\"|'[^'\n]*'|[^\s,;\]<>]+)"), r"\1[REDACTED]"),
    (re.compile(r"(https?://hooks\.slack\.com/services/)[^\s\"'<>]+|(?:https?://(?:canary\.)?discord(?:app)?\.com/api/webhooks/)[^\s\"'<>]+"), "[REDACTED WEBHOOK]"),
)
TOKEN_FIELDS = ("input_tokens", "cached_input_tokens", "output_tokens", "reasoning_output_tokens")


def redact(text):
    count = 0
    for pattern, replacement in REDACTIONS:
        text, substitutions = pattern.subn(replacement, text)
        count += substitutions
    return text, count


def model_payload(value):
    """Return a scrubbed copy without mutating the locally stored originals."""
    if isinstance(value, str):
        return redact(value)
    if isinstance(value, dict):
        children = {key: model_payload(item) for key, item in value.items()}
        return {key: item for key, (item, _) in children.items()}, sum(n for _, n in children.values())
    if isinstance(value, list):
        children = [model_payload(item) for item in value]
        return [item for item, _ in children], sum(n for _, n in children)
    return value, 0


def excerpt(prompt, limit):
    # Scrub before truncating so a partial credential cannot evade detection.
    text, count = redact(prompt["text"])
    return {"id": prompt["id"], "text": text[:limit]}, count


def write_json(path, data):
    with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", delete=False, dir=path.parent) as stream:
        temp = Path(stream.name)
        try:
            json.dump(data, stream, ensure_ascii=False, indent=2)
            stream.close()
            temp.replace(path)
        finally:
            temp.unlink(missing_ok=True)


def usage_path(library):
    return library.with_suffix(library.suffix + ".runs.jsonl")


def token_usage(output):
    counts = Counter()
    for line in (output or "").splitlines():
        try:
            event = json.loads(line)
        except (UnicodeDecodeError, json.JSONDecodeError):
            continue
        if not isinstance(event, dict) or event.get("type") != "turn.completed":
            continue
        usage = event.get("usage")
        if not isinstance(usage, dict):
            continue
        for field in TOKEN_FIELDS:
            count = usage.get(field)
            if type(count) is int and count >= 0:
                counts[field] += count
    if "input_tokens" in counts and "cached_input_tokens" in counts:
        counts["uncached_input_tokens"] = max(0, counts["input_tokens"] - counts["cached_input_tokens"])
    return dict(counts)


class Run:
    def __init__(self, library, operation, model, effort):
        self.path = usage_path(library)
        self.run_id = uuid4().hex
        self.operation = operation
        self.model = model
        self.effort = effort
        self.start = time.monotonic()

    def record(self, phase, status, started, output=None, redactions=0):
        row = {
            "run_id": self.run_id, "operation": self.operation, "phase": phase, "status": status,
            "time": datetime.now(timezone.utc).isoformat(), "elapsed_seconds": round(time.monotonic() - started, 3),
            "model": self.model, "reasoning_effort": self.effort, "redactions": redactions,
            "tokens": token_usage(output),
        }
        try:
            fd = os.open(self.path, os.O_APPEND | os.O_CREAT | os.O_WRONLY, 0o600)
            with os.fdopen(fd, "a", encoding="utf-8") as stream:
                fcntl.flock(stream, fcntl.LOCK_EX)
                stream.write(json.dumps(row, separators=(",", ":")) + "\n")
        except OSError:
            print("Warning: could not write local usage metadata.", file=sys.stderr)

    def request(self, instructions, data, schema, phase, redactions=0):
        data, additional = model_payload(data)
        started = time.monotonic()
        status, events = "failed", None
        try:
            with tempfile.TemporaryDirectory(prefix="prompt-library-") as temp:
                directory = Path(temp)
                schema_path = directory / "schema.json"
                answer = directory / "answer.json"
                schema_path.write_text(json.dumps(schema), encoding="utf-8")
                args = [
                    "codex", "exec", "--json", "--ephemeral", "--ignore-user-config", "--skip-git-repo-check",
                    "--sandbox", "read-only", "--disable", "shell_tool", "--disable", "hooks",
                    "-c", 'web_search="disabled"', "--output-schema", str(schema_path),
                    "--output-last-message", str(answer), "--color", "never",
                ]
                if self.model:
                    args.extend(["--model", self.model])
                if self.effort:
                    args.extend(["-c", f"model_reasoning_effort={json.dumps(self.effort)}"])
                result = subprocess.run(
                    [*args, "-"], input=instructions + "\n" + json.dumps(data, ensure_ascii=False),
                    cwd=directory, text=True, capture_output=True, timeout=600,
                )
                events = result.stdout
                if result.returncode or not answer.is_file():
                    raise ValueError(f"codex exec failed (exit {result.returncode}). Check Codex login and CLI support.")
                response = json.loads(answer.read_text(encoding="utf-8"))
                status = "completed"
                return response
        except subprocess.TimeoutExpired as error:
            events = error.stdout
            status = "timeout"
            raise
        finally:
            self.record(phase, status, started, events, redactions + additional)
