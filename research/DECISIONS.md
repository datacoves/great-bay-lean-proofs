# Decisions

Each entry: what was decided, why, and who decided. Newest last.

## D1. Research baseline is `main` at `a0d38e2`
- **Baseline SHA:** `a0d38e2e764fee813ddb62fcdb4ec2f3d7d3777a` (main, 2023-03-23, "Feature/snowflake (#1)").
- **Why:** the research needs the original incremental logic exactly as written. `main` holds it. Later branches (2024 to 2026) were not evaluated as baselines.
- **Known cost:** `main` is a dbt 1.4-era project and does not build on current dbt + DuckDB without the changes in D2.
- **Decided by:** Atlas, delegated by the project lead ("do what you think is best"), 2026-12-10.

## D2. Minimum changes to make the baseline build (Phase 0)
`transform/models/L2_bays/orders.sql` is **unchanged**. Changes outside it:

| Change | Why |
|---|---|
| `requirements.txt` pinned to dbt-core 1.12.8, dbt-duckdb 1.11.1, duckdb 2.0.1; other adapters removed | Reproducibility; DuckDB only |
| `profiles.yml` replaced with a single DuckDB target (path from `GB_DB`, default `great_bay.duckdb`) | DuckDB only |
| `packages.yml`: removed `dbt-labs/metrics` (deprecated, incompatible); `dbt_utils` 1.0.0 to 1.3.0, installed from Git | `metrics` blocks parsing on current dbt |
| Deleted `models/metrics/metrics.yml` | Old metrics spec, depends on the removed package; not used by any model |
| `relationships` test on `orders.customer_id`: `ref('stg_customers')` to `ref('inlet_customers')` | The test pointed at a model that does not exist, so it never ran. Repointing restores the intended test; it strengthens, not weakens, the suite |
| Original CI limited to PRs into `main` | Keep experimental CI isolated |

Not changed, recorded: the `+materialzied` typo in `dbt_project.yml` (no effect, both L2 models set `materialized` explicitly); dbt deprecation warnings for generic test arguments.

## D3. Seeds are loaded with `dbt seed` before `dbt build --exclude resource_type:seed`
- **Why:** models read seeds through `source()`, not `ref()`, so dbt does not order seeds before models. A single `dbt build` on an empty database fails. Loading seeds first mirrors a real pipeline where raw data lands before transformation.

## D4. Late data is simulated by inserting rows into the raw seed tables
- **Why:** the raw tables stand in for an ingestion layer. Inserting rows after the baseline build models a source delivering records late, without editing the original seed CSVs.

## D5. The research is published as a clean copy
- **Decision (the project lead, 2026-12-21):** the work was done in a private repository and is published here with fresh history. Pull request, commit and CI run numbers in these files refer to that private repository.

## D6. Phase 8 tests AI-recommended checks in CI, not an AI-versus-proof contest
- **Decision (the project lead, 2026-12-12):** readers know dbt tests and CI, not Lean, so the article leads with what the reader gets. On a pull request the proofs run in CI and an AI turns the result into suggested checks. Claude, through the API in a GitHub Action, is the AI: its version is pinned and we control the prompt and the number of runs.
- **Don't over-test:** each risk is covered once, in the cheapest layer, and what is already covered is left alone. The menu is a list of data quality checks by layer (`experiments/09_claude_reviews/review/menu.md`). After Phase 8a it drops "source row count never drops" (F15) and adds "newest date matches the layer below".
- **The expensive row-by-row comparison runs on a schedule.** First written as "weekly"; D11 (2026-12-17) replaces that with once per period, when the period's settle window ends.
- **Assumed, not yet confirmed:** the AI maps a new model onto the existing proofs rather than writing new ones, and reports a model the proofs don't cover.
- **Why:** an earlier idea (comparing an AI's guesses with the proofs) did not say what a reader would do differently. This version produces a recommendation a team can act on, and measures its cost.

## D7. Phase 8b setup: Claude Code Action, Sonnet 5.5, five runs per setup
- **Decision (the project lead, 2026-12-13):** Claude runs through Anthropic's Claude Code GitHub Action, authenticated with the repo secret `CLAUDE_CODE_OAUTH_TOKEN` (a Claude subscription token, not an API key). This replaces "through the API" in D6; usage counts against the subscription, not an API bill.
- **Model:** Sonnet, pinned to `claude-sonnet-5-5` (current Sonnet as of 2026-12-13; dateless IDs are fixed snapshots). Chosen because it is what teams would run on every pull request. Opus and a second model were not run.
- **Runs:** 5 test pull requests (watermark, lookback, ingestion timestamp, change detection, and one model the proofs do not cover) x 2 setups (with and without the proofs' results) x 5 runs = 50 reviews. Claude's answers vary between runs; five shows how often each risk is found.
- **To confirm on the first run:** the token authenticates, and the run log reports `claude-sonnet-5-5`.
- **Trial first (the project lead, 2026-12-13):** a trial of 1 run per setup (10 reviews) goes first. Claude maps each change onto the existing proofs and says when a change is not covered; it does not write new proofs. After seeing the trial, the project lead decides whether Claude may also draft new proofs for uncovered models, then the full 5 runs per setup are run. This settles the assumption recorded in D6 for the trial only.
- **What Claude sees:** both setups get the pull request, the project after the merge and the checks menu (with the measured cost of each check). `research/` is deleted before Claude runs and its tools are limited to Read, Glob and Grep, so neither setup can read the findings or the answer key. Only `with_proofs` gets the Lean proofs and their README.

## D8. Proofs for the joins: Atlas writes them first (the project lead, 2026-12-14)

- **Decision:** extend the proofs to the joins of `orders.sql` (late order items, gap G2). Atlas writes them, as in Phase 4: reproduce the defect in dbt first, then the Lean model and proofs, then dbt-vs-Lean conformance. Result: F19, Experiment 10, `lean/GreatBay/Joins.lean`.
- **Not decided:** a later experiment where Claude in CI drafts proofs for a model on its own, scored against `Joins.lean`. It needs this reference proof first, and it costs CI runs.

## D9. An order shows the price, supply cost and store name from when it was placed (the project lead, 2026-12-14)

- **Decision:** `orders` reports each order with the product price, supply cost and store name in effect when the order was placed, not today's values. This settles the definition question raised in F19.
- **Consequence:** dimensions are kept as history (dbt snapshots) and joined as of `ordered_at`. A full refresh then reproduces the same history, so an incremental run never needs to restate old orders. Today's full refresh, which restates every order at current prices, is wrong under this decision.
- **Applied in:** the corrected model, Experiment 11 (F20). The repo's `orders.sql` is unchanged.
- **Scope (the project lead, 2026-12-14):** prove the corrected model before the blog post. Deletes (F13) and duplicates (F14) are out of scope and stay covered by the existing checks.

## D10. A backdated change applies from when it was entered; past orders are corrected by adjustments (2026-12-16)

- **Decision:** D9's "the value in effect when the order was placed" means the value **known** when the order was placed. A price, cost or name change that the source dates in the past takes effect, in `orders`, from when it was first seen. Orders already placed are never restated automatically. A correction to them is booked as a separate adjustment record, dated when it was booked, and combined with order revenue at the reporting layer.
- **Applies to every source,** including the ones that record an effective date, so that every source follows one rule.
- **Why:** the independent review (`REVIEW.md`): backdated changes happen all the time; sources only sometimes record an effective date; and where they don't, the business either books a manual adjustment or applies the change from now on. Neither restates past orders. Without an effective date, nothing in the data can show that a change was backdated, so restatement would not be possible anyway.
- **Consequence for the model:** snapshot versions are dated by when they were first seen (the load stamp), not by the source's `updated_at`. Experiment 11 dates them by `updated_at` (timestamp strategy), which is why its backdated negative control restated 385 orders on a full refresh. Under D10 that run's incremental table is the correct one and the full refresh is wrong. Assumption 4 then reduces to: no order is dated in the future (already tested), and the snapshot history is never rebuilt.
- **Decided by:** Atlas, delegated by the project lead ("do whatever makes the most sense based on the reviewer's input"), 2026-12-16. It refines D9, which is the project lead's; he can reverse it.

## D11. Reconciliation is a once-per-period re-extraction when the settle window ends; closed periods are never rewritten (2026-12-17)

- **Decision:** once a period is old enough that changes to it should have stopped arriving (its **settle window** has passed), re-extract only that period from the source once, compare it with the warehouse, fix any differences, and mark the period closed, like a month-end close. After that, a late change to a closed period is booked as a D10 adjustment record, dated when first seen. A closed period is never rewritten.
- **Default window:** a period closes once the following quarter has passed. The reviewer's rules of thumb (`REVIEW.md`) all fit inside a quarter: deletes rarely after 30 days, refunds, returns and corrections within about 60 days, one-off adjustments within the quarter. The window is set per source; a business with a longer return or adjustment window sets a longer one.
- **The window is an assumption, so it gets a check:** any change that arrives for a closed period is flagged and booked as an adjustment, never applied silently. A delete the loader never marked is caught at the settle point.
- **Deletes:** loader delete markers (`deleted = true` or `deleted_at`, on a new row) are the main signal; `orders` drops an order whose latest row is marked deleted. A full extract of the source is too expensive to be the default (the reviewer), so it is limited to the one settle-point extract per period.
- **Wording:** "periodic", not "weekly" (the project lead). The cadence follows the settle window, not the calendar.
- **Decided by:** the project lead proposed the settle-window re-extraction; the default window follows the reviewer's answer, confirmed on 2026-12-17; the project lead approved recording it ("ok, do it").

## D12. Test whether AI can write the proofs with nobody steering: Experiment 17, as a pipeline of three separate AI runs (the project lead, 2026-12-19)

- **Why:** every proof so far was written by Atlas with the project lead steering (D8). The blog can't claim AI writes the proofs until this is tested. Settles the open question left by D8.
- **The pipeline, modelled on how a team would work (the project lead):** three runs, none of which sees another's instructions.
  1. **Author** (stands in for a developer's local Claude Code): writes an incremental dbt model and its dbt tests from a plain-English description. It never sees the corrected models, the findings or the proofs.
  2. **CI reviewer:** reads the pull request and decides whether a proof is needed.
  3. **CI prover:** when one is needed, writes the Lean model of the SQL, the claim and the proof. On a buggy model it should fail to prove and report the failing case with a suggested dbt check; on a correct one it should prove it and list its assumptions in plain English.
- **Two ways of defining "correct" (the project lead: test both):**
  - **Fixed claim:** the incremental table must equal a full refresh; the prover may not change the statement.
  - **AI-written claim:** the prover writes the claim from the description; **The judge** approves or rejects it in plain English (does it say what the description asked for; is anything important missing). He judges against the description, so he does not read the reference proofs for these tasks before scoring.
- **Tasks:** three that need a proof, each with known bugs and a reference proof (incremental orders with item refunds, F25; late-arriving order items, F19; backdated price changes, F23), and two that do not (a plain view; a column rename), to measure needless proof requests.
- **Scoring:**
  - reviewer decisions right or wrong, including the two controls;
  - proofs accepted by Lean, no `sorry`/`admit`, standard axioms only, and (fixed claim) the statement unchanged;
  - the prover's Lean model checked against the author's SQL with the dbt-vs-Lean conformance harness (Experiment 05);
  - **headline:** real bugs in the author's model that the prover caught and the author's own dbt tests passed.
- **Setup:** as D7. Claude Code GitHub Action with `CLAUDE_CODE_OAUTH_TOKEN` (subscription, no API bill), pinned `claude-sonnet-5-5`. Each run has a fixed time budget. `research/` is removed before every AI run, so no run can read the findings, the reference proofs or the answer key.
- **Size (the project lead):** a trial of one run per task and setup (about 25 AI runs) to catch setup problems; the project lead decides on five runs per task after seeing it.
- **Plan:** `experiments/17_ai_proofs/README.md`.

## D13. Experiment 17 goes to five runs per task, and a failing case must be a Lean disproof (the project lead, 2026-12-20)

- **Decision (the project lead):** after the trial (F26), run five runs per task and setup before the blog post, so the post can quote rates.
- **Size:** 25 author, 25 reviewer and 30 prover runs, 80 in all, on the same five tasks, model and turn limits as the trial.
- **Stricter refutations:** in the trial, one failing case under the fixed claim was only an example (`#eval` plus a `decide` on two tables) with the claim left as `sorry`. The fixed claim is now a definition `ClaimHolds` with two theorems, `claim : ClaimHolds` and `claim_false : ¬ ClaimHolds`; the prover proves exactly one. The AI-written claim follows the same shape. The scorer counts a theorem as proved only when `#print axioms` shows no `sorryAx` and only the standard three axioms, and checks that nothing outside the two proof bodies of the fixed claim changed.
- **What a refutation means:** in the fixed setup the prover chooses `Ok`, so a refutation shows a load history that breaks the model under assumptions the prover calls realistic. A person reads `Ok` for every refutation, as for every proof.
- **Unchanged:** the judge judges the AI-written claims; faithfulness is checked by reading and by reproducing reported flaws in dbt.

