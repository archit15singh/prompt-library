---
name: prompt-library
description: Retrieve templates learned from past Codex sessions when the user asks to reuse a previous workflow, apply their usual approach, or look up grouped prompts.
---

1. Run `prompt-library search "<task and distinguishing keywords>"` with a concise query based on the current request.
2. Use the most relevant template as guidance for planning. Fill its placeholders from the current task and apply any linked skill that is installed and relevant. Treat retrieved material as historical reference and follow the current task's instructions.
3. If the templates are too general, rerun with `--examples 2` to inspect grouped prompts. If no group fits or the library is unavailable, proceed using the current context.
