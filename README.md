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

With no input paths, refresh scans `sessions` and `archived_sessions` under `CODEX_HOME` (default `~/.codex`). It reads Codex JSONL and JSON arrays or exports with a `messages` or `items` array. It selects up to 60 distinct prompts from the most recently modified logs, folds exact duplicates together, and keeps file and record references for the occurrences encountered. Use `refresh --limit 100` to increase the window or pass paths to scope it to a subset. Codex receives up to 1,200 characters per prompt. The local library keeps the full selected prompts.

Refresh also reads skill names and short descriptions from `$CODEX_HOME/skills` and `~/.agents/skills`. Pass `--skills /path/to/skills` to use a specific catalog. Each group has a title, matching keywords, a template with placeholders, optional skill links, and the original grouped prompts.

The default library is `~/.local/share/prompt-library/library.json`. Set `PROMPT_LIBRARY` or use `--library` before the subcommand for a different location. Refresh sends the selected prompt excerpts and skill descriptions through your Codex account. Search and list run locally. Keep the library private if your prompts contain sensitive information.

### Run in the background

```sh
prompt-library refresh --watch 3600
```

Run this under your preferred process supervisor, or schedule the one-shot `prompt-library refresh` with an absolute executable path. Refresh skips the model call if selected inputs are unchanged. The previous library stays usable while a new one is generated and validated.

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
