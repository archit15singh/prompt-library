# Open-source comparison for Prompt Library

Reviewed 2026-12-03. This compares tools that extract human prompts, find reusable
workflows, or retrieve their supporting evidence. Rank reflects fit for our
Codex-first library at its current scale, how much the feature improves an
observed weakness, and how much additional code or infrastructure it needs.

## What the comparison focused on

- Codex sessions can repeat material across human sessions, spawned threads,
  and scripted runs. Source origin and independent human-session evidence
  should be counted separately from total prompt occurrences.
- Prompt Library uses a bounded recent window for hourly curation. Monthly and
  project-scoped backfills need checkpointing and exact coverage.
- Structured search already supports examples on demand and can abstain. The
  comparison favors improvements to the existing retrieval path.

## Ranked feature inventory

| Rank | Feature | Decision for Prompt Library | Evidence |
|---:|---|---|---|
| 1 | Human, spawned and scripted source separation | **Build.** Read session metadata once. Retain all records for audit, count evidence from human sessions separately, and give users a way to include other sources. Treat unknown origin separately. | [sessiongrep Codex adapter](https://github.com/braincompany/sessiongrep/blob/e8b94ec57d0a07d96544c87476816801d3e5c740/src/providers/codex.rs#L81-L166), [FAQ extractor](https://github.com/kishormorol/cli-faq-shortcuts/blob/a9a19c081662a00a5df4f9fdaf8e5a5ec49e4594/scripts/extract_asks.py#L190-L219) |
| 2 | Local redaction before model submission | **Build.** Apply narrow, tested credential and private-link masking to outgoing excerpts in both refresh and backfill. Preserve approved local original text and count redactions without recording the values in logs. Treat redaction as best effort. | [FAQ redaction code](https://github.com/kishormorol/cli-faq-shortcuts/blob/a9a19c081662a00a5df4f9fdaf8e5a5ec49e4594/scripts/extract_asks.py#L104-L145), [sessiongrep collection](https://github.com/braincompany/sessiongrep/blob/e8b94ec57d0a07d96544c87476816801d3e5c740/src/collect.rs#L193-L218) |
| 3 | Evidence across independent sessions | **Build.** Show unique prompts, occurrences, and distinct human sessions separately. Preserve project and timestamp, and show two representative examples from different sessions when available. | [cc-sessions recurrence evidence](https://github.com/FlorianBruniaux/cc-sessions/blob/b480e27d7069cce87621c0c75b7701b4e8d234b5/cc-sessions#L793-L960), [skill-miner evidence workflow](https://github.com/Sagart-cactus/skill-miner/blob/b88bdb712806053c73a12d206608f72126f2a759/skills/skill-miner/SKILL.md#L10-L74) |
| 4 | First-class date and project scoped backfill | **Build.** Support explicit date bounds in the CLI, project filtering, resumable batches and exact archive coverage. Use turn timestamps. Keep scope discoverable in the existing viewer. | [FAQ date filters](https://github.com/kishormorol/cli-faq-shortcuts/blob/a9a19c081662a00a5df4f9fdaf8e5a5ec49e4594/scripts/extract_asks.py#L334-L407), [CCS session metadata/filter](https://github.com/mblode/claude-code-search/blob/cf5dc21b810eb62ca1e1b36b8ab3b158b586302b/src/services/codex.ts#L143-L200) |
| 5 | Explain search hits and inspect provenance | **Build.** Return the matching field and a short excerpt, with an optional source reference. Reuse the current ranking and requested-example path. | [sessiongrep matched source and snippet](https://github.com/braincompany/sessiongrep/blob/e8b94ec57d0a07d96544c87476816801d3e5c740/src/db.rs#L285-L418), [CCS highlighting](https://github.com/mblode/claude-code-search/blob/cf5dc21b810eb62ca1e1b36b8ab3b158b586302b/src/utils/highlight.ts) |
| 6 | Cost and run accounting | **Build.** Record model, effort, duration, status, and explicitly available input, cache and output token counts per refresh or backfill. Treat usage and billed cost separately. | [sessiongrep token collection](https://github.com/braincompany/sessiongrep/blob/e8b94ec57d0a07d96544c87476816801d3e5c740/src/collect.rs#L36-L147) |
| 7 | Corrections as reusable workflow evidence | **Adapt.** Keep a brief correction and its surrounding turn references. Distinguish the recurring task, the preferred method, and an ordered workflow when the data supports one. | [skill-distill workflow concept](https://github.com/fielding/skill-distill/blob/0b727dd04d794deb29e987264d61c58479e6fd89/SKILL.md#L81-L193), [skill-optimizer discovery rubric](https://github.com/hqhq1025/skill-optimizer/blob/b9ffd1513e84136b72e2b6f041dc1ebfd9e23a84/skills/skill-miner/references/discovery-rubric.md#L37-L44) |
| 8 | Paired evals and near-miss queries | **Extend what exists.** Add problems where one real correction changes the outcome, near misses that should abstain, and source deduplication fixtures. Reuse the paired eval runner. | [skill-optimizer trigger tests](https://github.com/hqhq1025/skill-optimizer/blob/b9ffd1513e84136b72e2b6f041dc1ebfd9e23a84/skills/skill-personalizer/references/personalization-rubric.md#L50-L66) |
| 9 | Draft a shortcut from a proven group | **Adapt later.** Start with an optional preview grounded in distinct sessions. Reuse an existing skill or command when possible. Apply changes to a skill only after separate review. Short confirmations can stay searchable. | [FAQ skill proposal](https://github.com/kishormorol/cli-faq-shortcuts/blob/a9a19c081662a00a5df4f9fdaf8e5a5ec49e4594/SKILL.md#L55-L130), [skill-miner evidence workflow](https://github.com/Sagart-cactus/skill-miner/blob/b88bdb712806053c73a12d206608f72126f2a759/skills/skill-miner/SKILL.md#L10-L74) |
| 10 | Incremental per-file extraction cache | **Measure first.** Borrow path, size and mtime caching if repeat scans are slow. Commit cache updates atomically and retain entries across narrower queries. A whole-library fingerprint already avoids unchanged model calls. | [cc-sessions parsed cache](https://github.com/FlorianBruniaux/cc-sessions/blob/b480e27d7069cce87621c0c75b7701b4e8d234b5/cc-sessions#L688-L790), [sessiongrep indexer](https://github.com/braincompany/sessiongrep/blob/e8b94ec57d0a07d96544c87476816801d3e5c740/src/indexer.rs) |
| 11 | Offline repeated phrases and near-duplicate grouping | **Defer.** Useful as a review aid for curation or to sample examples. Distinct shorter prompts and paraphrases still need intent-aware handling. Skip fixed promotion thresholds. | [cc-sessions offline and Jaccard discovery](https://github.com/FlorianBruniaux/cc-sessions/blob/b480e27d7069cce87621c0c75b7701b4e8d234b5/cc-sessions#L793-L963) |
| 12 | Additional adapters and portable transcript exports | **Defer.** The Codex adapter is the one that needs fidelity now. Add another reader when history from a second tool matters, with tests per record format. | [CCS multi-source loader](https://github.com/mblode/claude-code-search/blob/cf5dc21b810eb62ca1e1b36b8ab3b158b586302b/src/services/loader.ts#L127-L155), [skill-optimizer scanner](https://github.com/hqhq1025/skill-optimizer/blob/b9ffd1513e84136b72e2b6f041dc1ebfd9e23a84/skills/skill-miner/scripts/scan_sessions.py) |
| 13 | SQLite full-text ranking, persisted sessions and caching | **Defer.** Revisit when the current search measurably slows down or retrieval quality on a larger labeled set stalls. Consider FTS5 before a vector service. | [sessiongrep DB](https://github.com/braincompany/sessiongrep/blob/e8b94ec57d0a07d96544c87476816801d3e5c740/src/db.rs), [SQLite FTS5](https://www.sqlite.org/fts5.html) |
| 14 | Interactive terminal UI, previews, copy modes and schema command | **Keep the existing UI and CLI.** A match highlight is useful. The browser already offers copy and preview, and the agent already has JSON search output. A second UI would add maintenance for little benefit. | [CCS UI](https://github.com/mblode/claude-code-search/blob/cf5dc21b810eb62ca1e1b36b8ab3b158b586302b/src/app.tsx), [CCS CLI](https://github.com/mblode/claude-code-search/blob/cf5dc21b810eb62ca1e1b36b8ab3b158b586302b/src/cli.ts#L145-L191) |
| 15 | MCP search, transcript resume, export and generalized publishing | **Skip for now.** The retrieval skill already gives Codex a direct entry point. Session continuation and public export bring a different set of workflows and disclosure choices. | [sessiongrep interfaces](https://github.com/braincompany/sessiongrep/tree/e8b94ec57d0a07d96544c87476816801d3e5c740/src), [skill-optimizer publication rubric](https://github.com/hqhq1025/skill-optimizer/blob/b9ffd1513e84136b72e2b6f041dc1ebfd9e23a84/skills/skill-generalizer/references/publication-rubric.md#L12-L42) |
| 16 | Copy and application telemetry | **Defer.** If adoption becomes a question, opt into content-free local events and keep retrieved, copied and explicitly applied events separate. A text match or file read alone does not prove successful application. | [cc-skill-usage event semantics](https://github.com/FlorianBruniaux/cc-skill-usage/blob/01c801ecbc64be9f7a3d592447be790ab107b260/cc-skill-usage#L372-L447) |

## Clone manifest and review limits

| Checkout | Revision and license | Review coverage |
|---|---|---|
| `cc-sessions` | `b480e27`, MIT | Single-file runtime, benchmark scripts, repo hook and settings. Ran local discovery and deep search on isolated synthetic sessions. |
| `skill-distill` | `0b727dd`, no license found | All extractor and merger source plus the instructional workflow. Synthetic nested Codex records were missed by the full-transcript adapter. Used as design reference only. |
| `claude-code-search` | `cf5dc21`, MIT | All first-party `src/` code and tests, implementation notes and package manifest. Static end-to-end read. |
| `cli-faq-shortcuts` | `a9a19c0`, Apache-2.0 | All three Python scripts, tests and the skill workflow. Upstream suite passed, with two platform-specific cases skipped. Tests use temporary synthetic history. |
| `sessiongrep` | `e8b94ec`, Apache-2.0 | Read all 18 first-party Rust implementation modules plus selected tests. Source-based review. |
| `skill-optimizer` | `b9ffd15`, MIT | Read the complete scanner, patterns, skill workflows, rubrics and site/deployment code. Synthetic checks showed the scanner can miss event-only Codex user prompts and corrections past its first-eight-prompt sample. |
| `skill-miner` | `b88bdb7`, MIT | Instruction-based workflows, harness guidance and plugin manifests. The checkout supplies no standalone scanner. |
| `cc-skill-usage` | `01c801e`, MIT | Followed directly from cc-sessions. Read its full Python executable and both test files. All 17 upstream tests passed. |

The recursive pass followed source links into adjacent usage tracking, local
ranking primitives and agent-learning papers. Scope remained on prompt mining
and retrieval. Dependencies, generated assets and every linked project were
outside the full-code review. Comparator tests used synthetic session data.

## Smallest next implementation

Ship two changes first. Add a Codex-origin field to collected prompt occurrences
and compute distinct human-session counts. Then put the same local redaction
function at the model boundary for hourly refresh and backfill. Verify with
synthetic parent/spawned replay fixtures and credential-shaped test strings.
Expose the counts next to the examples in the current UI, using the existing
local JSON format.

When copying literal source, preserve the applicable upstream notices. These
recommendations can be implemented in our existing Python modules without
vendoring a comparator.
