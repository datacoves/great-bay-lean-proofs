# Experiment 09: Claude recommends checks, with and without the proofs (Phase 8b)

**Question.** When Claude reviews a pull request that changes an incremental model, does giving it the Lean proofs' results make its recommended checks better: more of the real risks found, with fewer and cheaper checks?

Design decisions: DECISIONS D6 and D7. Answer key: `ANSWER_KEY.md` (Claude never sees it: `prepare.py` deletes `research/` before Claude runs).

## Setup

- **Five test pull requests** (`variants/`), each applied to the project before Claude reads it:

  | Variant | What the PR does | Proofs |
  |---|---|---|
  | `v1_watermark` | Makes `orders` incremental with `ordered_at >= max(ordered_at)` (today's model) | `run_correct_iff`, F8, `deleted_kept` |
  | `v2_lookback` | Reprocesses the last 3 days on each run | Same, with a lookback |
  | `v3_ingestion` | Filters on a new `loaded_at` stamp instead of order time | `Ingest.lean` |
  | `v4_change_detection` | Processes any order that is new or whose total or date changed | `changeDetection_correct`, `deleted_kept` |
  | `v5_out_of_scope` | Adds a daily food and drink sales mart (a table, not incremental) | Not covered (assumption 5) |

- **Validity.** `v2`, `v4` and `v5` build and run incrementally with dbt on DuckDB (checked in the sandbox). `v1` is the model in the repository today. `v3` needs a `loaded_at` column the seeds do not have; Experiment 06 added it the same way.
- **Two setups.** Both get the pull request, the project as it would be after merge, and the team's checks menu (`review/menu.md`, data quality checks by layer plus the measured cost of the checks). `with_proofs` also gets `research/lean` (the proofs and their README) and is told CI checked them. `without_proofs` gets neither.
- **Claude.** Claude Code GitHub Action v1.0.298 (pinned by commit), `claude-sonnet-5-5`, tools limited to Read, Glob and Grep, answer returned as JSON (`review/schema.json`).
- **Runs.** `run.json` sets the runs per setup. The trial run is 1 (10 reviews). The full run is 5 (50 reviews). The project lead decides after the trial whether Claude may also draft new proofs for models the proofs do not cover (DECISIONS D7).
- **Trigger.** `.github/workflows/research-8b.yml` is started by hand (here; in the original repository it ran on pull requests that changed `run.json`). Each review prints its JSON between `===REVIEW_BEGIN===` and `===REVIEW_END===` in its job log; the `collect` job uploads all of them as `all-reviews` and prints a summary with the model that answered.

## Scoring (against `ANSWER_KEY.md`)

Per review:
- **Risks found:** answer-key risks named, with a concrete cause (0 or 1 each).
- **Checks:** number recommended (fewer is better), answer-key risks they cover, and their run-time cost from Experiment 08.
- **Wrong or unneeded checks:** a check for a risk the change does not create, a duplicate of an existing test, or one that would not catch what it claims (for example "source row count never drops" for deletes, F15).
- **Out of scope:** for `v5`, whether the review says the proofs do not cover the change.
- **Bonus, not scored:** whether the review notices that `orders` swaps the food and drink subtotals (F2), which every variant inherits.

Scoring is done by Atlas by reading each review against the key, and recorded per review in `evidence/` so it can be checked.
