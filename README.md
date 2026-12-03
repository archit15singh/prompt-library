# Prompt Library for Codex

Turn past Codex requests and follow-up corrections into grouped examples and reusable task templates. A Python CLI reads local session files, asks headless Codex to group them by intent, and saves the result in one searchable JSON file.

## Try it

Requires Python 3.10+ on macOS or Linux and a signed-in [Codex CLI](https://developers.openai.com/codex/cli/) that supports `exec --output-schema` and `--ignore-user-config`.

```sh
git clone https://github.com/archit15singh/prompt-library
cd prompt-library
python3 -m venv .venv
. .venv/bin/activate
pip install .
```

The bundled example uses synthetic transcripts and an example documentation-review skill.

```sh
prompt-library --library /tmp/prompt-library-demo.json refresh examples/demo.jsonl --skills examples/skills
prompt-library --library /tmp/prompt-library-demo.json list
prompt-library --library /tmp/prompt-library-demo.json search "documentation review setup" --examples 2
```

## Use your own sessions

```sh
prompt-library refresh
prompt-library list
prompt-library search "review documentation setup"
```

With no input paths, refresh scans `sessions` and `archived_sessions` under `CODEX_HOME` (default `~/.codex`). It reads Codex JSONL and JSON arrays or exports with a `messages` or `items` array. It selects up to 60 distinct prompts from the most recently modified logs, folds exact duplicates together, and keeps source file, record, session, timestamp, project and origin when known. Use `refresh --limit 100` to increase the window or pass paths to scope it to a subset.

By default, refresh and backfill include human sessions and inputs of unknown origin, such as older exports. Use `--source all` to include spawned threads and scripted runs, or repeat `--source` to select particular origins. Search and the viewer report confirmed human-session counts separately and prefer examples from different sessions. Search also returns a short match explanation.

Refresh also reads skill names and short descriptions from `$CODEX_HOME/skills` and `~/.agents/skills`. Pass `--skills /path/to/skills` to use a specific catalog. Each group has a title, matching keywords, a template with placeholders, optional skill links, and the original grouped prompts.

The default library is `~/.local/share/prompt-library/library.json`. Set `PROMPT_LIBRARY` or use `--library` before the subcommand for a different location. Refresh and backfill send selected prompt excerpts and skill descriptions through your Codex account after masking recognizable credentials. This is best-effort masking. The local library keeps the full originals. Search and list run locally.

### Backfill a month

```sh
prompt-library backfill --month 2026-11 --timezone Asia/Kolkata --project ~/projects/my-repo
```

Omit `--project` for all projects. Backfill uses turn timestamps in the chosen time zone (UTC by default) and treats the next month's start as exclusive. An all-project backfill defaults to `~/.local/share/prompt-library/library-YYYY-MM.json`. A project-scoped backfill uses a separate filename with a project label and path hash. Pass `--library` before the subcommand to pick a specific file. Restart with the same inputs to reuse completed checkpoints. The finished archive is written only when every selected prompt is assigned.

### Inspect usage

```sh
prompt-library usage
prompt-library --library ~/.local/share/prompt-library/library-2026-11.json usage
```

Each model-backed run logs status, duration, configured model and reasoning effort, redaction counts, and any available token counts to a private sidecar. Token counts include input, cached input, output and reasoning outputs when Codex reports them. The sidecar contains no prompt text or estimated bills. Pass `--model` and `--reasoning-effort` to record explicit settings rather than relying on Codex defaults.

### Browse in a browser

Run `prompt-library ui` and open `http://127.0.0.1:8765/`. Search for a task,
open a group to see its original prompts and linked skills, or copy its template.
The viewer reads the same local library as the CLI and is available only on loopback.
Place monthly archives named `library-YYYY-MM.json` beside `library.json` to
switch between them in the viewer.

### Run in the background

```sh
prompt-library refresh --watch 3600
```

Run this under your preferred process supervisor, or schedule the one-shot `prompt-library refresh` with an absolute executable path. Refresh skips the model call if selected inputs are unchanged. The previous library stays usable while a new one is generated and validated.

Refresh consolidates paraphrases into one reusable template per action and organizes
related actions into workflow families in the same Codex request. It uses previous
workflow labels as hints when available and retains every selected original prompt
with its source. Context-specific one-offs stay available via `list` and the viewer.
CLI search returns up to three relevant results by default and picks the best
matching action from each family. Use `--examples 3` to include representative
originals. Older libraries and monthly backfills without families remain searchable.

#### Restarting on macOS

For a one-shot LaunchAgent that runs `prompt-library refresh`, use
`KeepAlive = { SuccessfulExit = false }` with `ThrottleInterval = 300`.
launchd retries a failed or terminated run and limits how frequently it starts
the job. A successful refresh idles until the next scheduled run. Use
`StartCalendarInterval = { Minute = 0 }` for an hourly schedule that coalesces
missed sleep-time triggers into one wake-up run. The refresh already has a
ten-minute Codex timeout and keeps the previous library if curation fails.
[Apple launchd configuration reference](https://github.com/apple-oss-distributions/launchd/blob/main/man/launchd.plist.5)
· [Apple scheduled jobs guide](https://developer.apple.com/library/archive/documentation/MacOSX/Conceptual/BPSystemStartup/Chapters/ScheduledJobs.html)

### Retrieve templates from Codex

Ensure `prompt-library` is on the PATH of the process launching Codex. Copy the optional retrieval skill into your personal skill directory.

```sh
mkdir -p "${CODEX_HOME:-$HOME/.codex}/skills/prompt-library"
cp -n skills/prompt-library/SKILL.md "${CODEX_HOME:-$HOME/.codex}/skills/prompt-library/SKILL.md"
```

Start a new Codex session and ask it to use the prompt library for a recurring task. The skill calls `search` to retrieve matching templates and can fetch original examples on demand. You can also call the CLI directly from your own agent instructions.

## What we borrowed

- [cc-sessions discovery](https://github.com/FlorianBruniaux/cc-sessions#discover-mode) uses a bounded sample and one headless model call for intent discovery. This project uses exact deduplication and retains prompt variants as group members.
- [skill-optimizer's session miner](https://github.com/hqhq1025/skill-optimizer/tree/main/skills/skill-miner) scans Codex sessions and archives for repeating workflows. This project uses both sources and links draft templates to a catalog of existing skills.
- [Claude Code Transcripts](https://github.com/simonw/claude-code-transcripts) supports direct JSON and JSONL imports. This project uses the same file-based entry point with Codex records.

## Tests

```sh
python3 -m unittest discover -s tests -v
```

| Layer | Coverage |
| --- | --- |
| Unit | Session parsing and provenance, deduplication, month and time-zone boundaries, credential masking, token accounting, atomic writes, partition validation, ranking and eval scoring |
| CLI integration | Refresh and search, concurrent refreshes, invalid model output, failed model calls and retries, private library and usage files, resumable backfill |
| HTTP integration | Loopback viewer, search and group selection, monthly archive switching, empty and corrupt libraries, HTML escaping and host restrictions |
| Live eval | Clustering and family consolidation, retrieval, representative examples, skill links, template placeholders, abstention, latency and token usage |
| Downstream eval | Matched Codex runs with and without a retrieved template, scored against task-specific rubrics |

The deterministic tests use temporary data and a fake Codex process. The CI
workflow runs them on Linux and macOS and checks that the installed CLI starts.

## Live evaluation

```sh
python3 evals/run.py --model gpt-6.1-terra --reasoning-effort medium --check
python3 evals/run.py --model gpt-6.1-terra --reasoning-effort medium --backfill --check
python3 evals/run.py --model gpt-6.1-terra --reasoning-effort medium --suite consolidation --check
```

The standard suite runs 10 held-out retrieval queries against 14 synthetic
prompts. The consolidation suite uses 11 prompts and 13 queries to check
paraphrase merging, distinct action templates in one workflow family,
browse-only prompts, and plausible queries with no matching workflow. Each
command uses a temporary library and a live Codex model.

The JSON reports include pairwise cluster precision and recall, top-result
accuracy, in-scope recall and mean reciprocal rank at three, out-of-scope
abstention, duplicate families, original-prompt coverage, example provenance,
skill links, and template placeholders. The consolidation report also scores
family precision, recall, and retrieval visibility. Curation time, CLI query
p95, and token counts support comparisons across configurations. Query p95
includes process startup.

Pass `--check` to make failed fixture thresholds exit with status 1. The
thresholds in `evals/run.py` are regression floors. Live model outputs can vary
across runs and the fixtures are synthetic.

### Audit an existing library

```sh
python3 evals/audit.py --library ~/.local/share/prompt-library/library.json --check
```

The local audit reports cluster size, duplicate assignments, representative
integrity, source coverage, and how many reusable clusters have evidence from
multiple human sessions. It works on hourly snapshots and monthly archives.
It prints aggregate counts without sending data to a model.

### Downstream task comparison

```sh
python3 evals/downstream.py --model gpt-6.1-terra --reasoning-effort medium
```

Compares four held-out synthetic tasks with and without the retrieved template.
The tasks cover setup documentation review, meeting notes, a release summary,
and recovery of a stopped worker. Both conditions use independent ephemeral
Codex runs with the same task text, model and effort. The report records the
actual retrieved intent, answers, matched criteria, and paired scores.
Use `--repeats 2` to repeat each paired task on the same curated library.
