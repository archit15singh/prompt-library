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

## Live evaluation

Run `python3 evals/run.py` to evaluate one live curation run through the CLI.
Add `--backfill` to evaluate the resumable archive path on that same fixture.
It creates a temporary library using 14 synthetic prompts with labeled intents,
four example skills, and ten separate retrieval queries. The JSON report includes
pairwise clustering precision and recall, top-result accuracy (including queries
with no relevant group), expected skill links, and template placeholder coverage.
The results measure curation and retrieval on this fixture. They vary by model
and do not measure how well a later agent executes the retrieved workflow.

In the initial live comparison, clustering precision and recall were both 100%
on the fixture, and all four expected skill links were present in both runs.
Search went from 8/10 to 10/10 after it stopped matching on common function words
alone. Both out-of-scope queries then returned an empty result.

With GPT-6.1 Terra at medium effort, both the single refresh and the batched
backfill retrieved the correct result or abstained on all 10 queries. The
refresh scored 100% pairwise precision and recall. The backfill scored 92.3%
precision and 100% recall because its catch-all grouped two unrelated one-offs.
Both assigned all 14 prompts and linked all four expected skills. After prompting
the backfill to keep clear one-off intents separate when the group budget allows,
a rerun reached 100% pairwise precision and recall, with the same retrieval score.

### Downstream task comparison

Run `python3 evals/downstream.py` to compare three held-out synthetic tasks with
and without the matching generated template. Both conditions use independent
ephemeral Codex runs with the same task text and model. The report includes the
answers and rubric checks for a documentation review, meeting summary, and
release notes. It makes one curation call and six task calls.

The initial run scored 12/13 without templates and 13/13 with templates. The
difference was the separation of meeting decisions from follow-ups. The
documentation and release-note tasks tied. This small comparison measures
checklist adherence on the fixture.
