# Findings

Status labels: **Verified** (reproduced, evidence in repo), **Hypothesis** (not yet tested), **Rejected** (tested, not true).

## F1. Late-arriving order is silently dropped. Verified.
Experiment: `research/experiments/01_late_order/`.

- Baseline: 59,199 orders, watermark `max(ordered_at)` = 2017-08-31 19:32.
- Batch 2 adds two orders: one on time (2017-09-01 09:15) and one late (placed 2017-08-20 12:00, delivered after the watermark moved on).
- Incremental `dbt build`: **succeeds, 29 of 29 tests pass.**
- Full refresh of the same data: also 29 of 29.

| Metric | Incremental | Full refresh | Difference |
|---|---|---|---|
| Orders in `orders` | 59,200 | 59,201 | 1 missing |
| Orders in source (`inlet_orders`) | 59,201 | 59,201 | 0 |
| Revenue (order_total) | 756,359.42 | 756,381.68 | 22.26 |
| August 2017 orders | 8,776 | 8,777 | 1 |
| August 2017 revenue | 108,687.94 | 108,710.20 | 22.26 |
| Affected customer lifetime orders | 108 | 109 | 1 |
| Affected customer lifetime spend | 2,463.36 | 2,485.62 | 22.26 |

The error propagates downstream to `customers`. The late order is never loaded on later incremental runs either: its `ordered_at` stays below every future watermark, so only a full refresh recovers it.

**Honest caveat for the article:** one order is a small dollar amount. The size of the error is the number and value of late records, which depends on the source system. No existing test compares the source row count to the target row count; a simple reconciliation test would catch this case. Experiment 02 confirms it (F6).

## F2. Food and drink subtotals are swapped. Verified (not an incremental defect).
In `orders.sql`, `subtotal_drink_items` sums prices where `is_food_item = 1`, and `subtotal_food_items` where `is_drink_item = 1`.

- In all 57,998 orders that have items, `subtotal_food_items` equals the drink total.
- Reported food subtotal 381,250.00; actual food subtotal 336,924.00. Drink is the mirror image.
- The test `subtotal_food_items + subtotal_drink_items = subtotal` passes, because swapping two terms keeps their sum.

This defect is independent of incremental processing. A proof of incremental correctness (full refresh equivalence) would **not** catch it, because the full refresh is wrong in the same way. It is the clearest example that a formal guarantee is only as good as the property it states.

## F3. Order cost double-counting. Rejected.
Hypothesis from the model docs ("multiple rows per supply_id as costs change"). Seed data: 65 supply rows, 29 distinct supply ids, 65 distinct (supply_id, sku) pairs. The rows are different supplies used by each product, not price history, so summing per product is correct for this data. It would become a defect if price history rows arrived.

## F4. Orders without items. Observation.
1,201 of 59,199 orders have no items in `raw_items`, so their subtotals are null. Not investigated yet.

## F5. A 3-day lookback window narrows the defect but does not remove it. Verified.
Experiment: `research/experiments/02_conventional_fixes/` (scenarios `original` and `lookback`).

Batch 2 adds three orders: on time, 2 days late and 11 days late (watermark 2017-08-31 19:32).

| Incremental filter | On time | 2 days late | 11 days late | Missing vs full refresh | Tests |
|---|---|---|---|---|---|
| Original | loaded | dropped | dropped | 2 orders, 33.92 | 29 of 29 pass |
| 3-day lookback | loaded | loaded | dropped | 1 order, 22.26 | 29 of 29 pass |

The lookback moves the boundary rather than removing it: any order later than the window is still dropped silently, and every test still passes. Choosing the window is a bet on the source system's worst-case delay, and it costs reprocessing the window on every run.

## F6. A source-to-target reconciliation test catches every dropped order. Verified.
Experiment: same, scenarios `original_recon` and `lookback_recon`. The test fails with one row per source order missing from `orders`.

- With the original filter: the test fails with 2 rows (both late orders).
- With the 3-day lookback: it fails with 1 row (the 11-day order).
- On every baseline and full-refresh build it passes (30 of 30).
- When it fails, `dbt build` skips `customers` and its 3 tests, so the error stops spreading downstream, but `customers` is left as of the previous run.

This is the strongest conventional result so far and **weakens the "tests can't catch it" framing** of the working title. Its limits:

- It detects but does not repair. Recovery still needs a full refresh or a manual backfill.
- It compares the full source and target tables on every run, which grows with the data.
- It only checks that each order is present. An order that was loaded and later corrected in the source (new amount, same id, same date) passes. Experiment 03 confirms this (F7).
- It is specific to this model's grain and key. It is a property someone had to think of and write, which is the same work a formal specification requires.

## F7. Corrections to orders already loaded are silently ignored; a presence test misses them. Verified.
Experiment: `research/experiments/03_corrections/`.

Batch 2 adds one new order and re-states two orders already loaded, each from 4.24 to 10.60: one placed 1.5 days before the watermark, one 31 days before.

| Incremental filter | Correction 1.5 days back | Correction 31 days back | Revenue short vs full refresh | Default tests | Presence test (F6) | Value test |
|---|---|---|---|---|---|---|
| Original | ignored | ignored | 12.72 | 29 of 29 pass | passes | fails, 2 rows |
| 3-day lookback | applied | ignored | 6.36 | 29 of 29 pass | passes | fails, 1 row |

- The order count is right, so the row-count or presence check from F6 passes. It catches orders that are missing, not orders that are wrong.
- A value reconciliation test, comparing each order's amounts with the source, catches every ignored correction. When it fails, `dbt build` skips `customers`, as in F6.
- The lookback window behaves as in F5: it moves the boundary. Corrections older than the window are lost silently.

What this adds to the argument:

- Each conventional check covers exactly the property someone thought to write: presence (F6), then amounts (F7). A correction to a column not in the value test, such as `location_id` or `customer_id`, would pass both (not tested here; it follows from what each test compares). The full property is "the incremental table equals the full refresh". Checking that directly means a full refresh, the cost incremental models exist to avoid.
- Stating that full property once, and proving the incremental logic satisfies it under written assumptions about the source, is the case for formal verification. F2 is the limit of that case: a proof of "incremental equals full refresh" says nothing if the full refresh itself is wrong.
- Reconciliation tests still only detect. Recovery needs a full refresh or a targeted backfill.

## F8. If the first run sees no orders, the model never loads any. Verified.
Experiment: `research/experiments/04_conventional_checks/` (part `empty_start`). Found by the randomised property test, not looked for.

On a first incremental run with an empty source, `orders` is created empty. Every later run filters on `ordered_at >= max(ordered_at)` of that empty table, which is null, so the filter selects nothing. The 3-day lookback has the same defect (`null - 3 days` is null).

- Reproduced on the full seeds: 0 rows after the first run, still 0 rows after 59,199 orders arrive.
- The model's existing tests on `orders` (unique, not null, the two expression tests) pass on the empty table.
- A full refresh recovers. So would the presence test from F6.
- Realistic trigger: a first deployment against a source that is not loaded yet, or a run after the target was truncated.

Nobody wrote a test for this case; random inputs hit it. A specification of the form "incremental equals full refresh" covers it without anyone thinking of it.

## Conventional checks compared (Experiments 02 to 04)

What each check catches on the defects found so far. "Catches" means the check fails when the defect is present.

| Check | F1/F5 late order | F7 correction | F8 empty start | F2 swapped subtotals | Cost per run | Written for |
|---|---|---|---|---|---|---|
| Existing schema tests | no | no | no | no | small | generic column rules |
| Lookback window (fix, not check) | repairs within window | repairs within window | no | no | reads window | lateness up to N days |
| Presence reconciliation (F6) | yes | no | yes | no | reads source and target in full | missing orders |
| Value reconciliation (F7) | no | yes | no | no | reads source and target in full | the amount columns it names |
| dbt unit tests | yes, if written | yes, if written | not tested | yes, if written | small, fixed inputs | each case someone writes |
| Randomised property test (incremental = full refresh) | yes | yes | yes (found it) | no | many small dbt runs; off the production path | the whole property, on generated data |
| Full-refresh comparison | yes | yes | yes | no | a full refresh plus a full diff | the whole property, on real data |
| Ingestion-timestamp filter (fix, not check; F12) | repairs, if the loader stamps monotonically | repairs, if corrections are restamped | no | no | small | a promise about the loader |
| Lean proof (Phase 4, `research/lean/`) | yes: correctness needs a condition the watermark breaks; example checked | yes: same condition; example checked | yes: proved for every source and lookback | no | none at run time; 1 s to check the proofs | the whole property, under stated assumptions |

Reading the table:

- Every check either targets one case someone thought of, or checks the whole property by paying for a full refresh (on real or generated data).
- No check based on "incremental equals full refresh" catches F2. That needs a statement of what the numbers should be, which a unit test can give for chosen inputs.
- A proof states the whole property once and holds for all inputs without a full refresh at run time. Phase 4 did this for the model of `orders` (F9). It proves the model, not dbt: whether dbt behaves like the model is tested in Phase 5.

"F8 empty start" for the presence test follows from what it compares; it was not run as a separate scenario.

## F9. Proved: the incremental model is correct exactly when every new or changed order passes the filter. Verified (Lean).
Proofs: `research/lean/` (Phase 4). Checked by Lean 4.15.0 with Batteries; no `sorry`; only Lean's standard axioms.

- **General result.** For any row filter, one incremental run gives exactly the full-refresh table if and only if every source row that is new or different from the target passes the filter. Under that condition revenue matches a full refresh.
- **The defects are failures of that condition.** F1 and F5 (late orders) and F7 (corrections) are orders outside the filter. F8 is the filter selecting nothing on an empty table; this one is proved for every lookback and every source.
- **Consequence for the lookback fix.** A lookback of N days is correct only if no order arrives, or is corrected, more than N days late. The proof makes that the written assumption instead of an unstated hope.
- **A filter that is always correct.** Comparing every source row with the target meets the condition by construction, at the price of reading both tables in full on every run.
- **Limits.** One row per order, no deletions, delete+insert run semantics, amounts as whole cents, transform not modelled. F2 is outside what these proofs can see. The proofs are about a model of `orders.sql`; that dbt matches the model is not proved (Phase 5 tests it).
- **Cost.** 220 lines, 14 theorems, about 1 s to check. No Mathlib needed.

## F10. dbt behaves like the Lean model on every input tried. Verified by testing (not proved).
Experiment: `research/experiments/05_conformance/` (Phase 5).

- 53 histories per filter (50 random, seeds 2000 to 2049, plus 3 edge cases), 4 runs each: **424 of 424 runs agree** row for row between dbt on DuckDB and the Lean reference (the same definition the F9 theorems are about).
- 186 of those runs compared tables that had already drifted from a full refresh. dbt and the model fail identically: same orders lost, same stale amounts kept.
- Edge cases agree too: the empty first batch (F8), the exact 3-day boundary (kept) and 1 second past it (dropped), and corrections inside and outside the lookback.
- This links the proofs to the real model on these inputs, and supports the stated assumptions (delete+insert, NULL watermark, whole cents in a FLOAT column). It is not a proof that dbt matches the model in general: small histories, one time zone, DuckDB only, no deletions.

## F11. A one-character regression (`>=` to `>`) slips past random testing with the lookback. Verified.
Evidence: `research/ci/evidence/mutant_gt_*.json` (Experiment 05 run on a copy of the model with the filter's `>=` changed to `>`; 20 random histories, seeds 2000 to 2019, plus the 3 edge cases).

- **With the 3-day lookback:** none of the 20 random histories caught it. The only case that did is the hand-written one with an order exactly 3 days behind the watermark: dbt drops it and the Lean model keeps it.
- **With the original filter:** 4 of the 20 random histories caught it, each through a correction to the most recent order, which `>` never re-reads.
- Random tests rarely land on an exact boundary. The Lean model fixes the boundary in one line (`m ≤ r.t + L`), and the conformance check compares dbt against that line. Here the hand-written edge case was what turned that precision into a failing check.
- Research CI runs this broken copy on every change and requires the conformance check to fail on it (`research/ci/`).

## F12. Filtering on load time fixes late orders only if the loader's timestamps never go backwards. Verified (proved and tested).
Experiment: `research/experiments/06_ingestion_timestamp/` (Phase 7). Proofs: `research/lean/GreatBay/Ingest.lean`.

- **Prediction first.** F9 holds for any filter, so with `where loaded_at >= (select max(loaded_at) from {{ this }})` a run is correct exactly when every new or changed row is stamped at or after the target's newest stamp (`ingest_correct_iff`, with a revenue corollary). That is a property of the loader, not of the dbt model.
- **Monotonic loader: fixed.** Late orders and reloaded corrections are all picked up. 0 of 17 random histories differ from a full refresh (F8 histories excluded, below).
- **Corrections that keep their old stamp: ignored.** 10 of 17 random histories end with stale amounts (12 orders, 63.60 short), like F7. This happens when a correction is an in-place update or merge that doesn't touch the audit column.
- **Rows committed late with their extraction time: dropped.** 9 of 17 random histories lose orders (12 orders, 204.58 short), like F1. This happens when a parallel or retried load job commits after a newer one.
- **F8 is untouched.** If nothing has been loaded before the first run, the table stays empty under every loader (3 of 20 random histories, and the hand-written case).
- **dbt matches the model.** 288 of 288 runs agree row for row between dbt on DuckDB and the Lean reference, including every run that went wrong.
- **What this means for the article.** The standard fix moves the correctness condition from "no order arrives late" to "no row is stamped behind the watermark". Both are promises about data outside the dbt project. The proof makes the promise explicit. Tests on the model's own output can't see it; only a check that reads the source again (F6, F7) or a full refresh catches a broken promise.

## F13. An order deleted upstream stays in the table forever, and neither reconciliation test sees it. Verified (proved and tested).
Experiment: `research/experiments/07_deletes_duplicates/` (Phase 7). Proofs: `research/lean/GreatBay/Assumptions.lean`.

- **Proved for every filter.** A run only replaces orders it selects, and it can only select orders still in the source. So a deleted order is never removed, and the table can never equal a full refresh again (`deleted_kept`, `deleted_never_full_refresh`). This covers the watermark, the lookback, the ingestion timestamp (F12) and the change-detection filter (F9): none of them repairs a deletion.
- **Tested.** In 12 of 20 random histories, deleted orders were still in the final table: 17 orders, 295.74 too much revenue. dbt matched the Lean model on every run.
- **Tests miss it.** In 4 of those 12 histories, all 9 tests pass, including both reconciliation tests. Both tests start from the source and look for the order in the target, so an order missing from the source is invisible to them. In the hand-written case (an old order deleted after loading) every test passes and revenue is 6.36 too high.
- **A deleted order can hide a late one.** If the deleted order was the newest, it keeps holding the watermark, so a late order older than it, but newer than everything left in the source, is dropped as well (`deleted_holds_watermark`). The presence test sees the dropped order, not the deleted one.
- **What catches it.** A check that starts from the target (orders in `orders` but not in the source), a full refresh, or soft deletes (a `deleted_at` column, which turns a deletion into a correction).
- This is assumption 2 of the F9 proofs failing. The proof states the assumption; no existing test checks it.

## F14. A duplicated order is caught by the existing `unique` tests, which check the proofs' first assumption. Verified (proved and tested).
Experiment: `research/experiments/07_deletes_duplicates/`. Proofs: `research/lean/GreatBay/Assumptions.lean`.

- **The property becomes the wrong specification.** If the source holds an order twice, a full refresh counts it twice too. An incremental run can equal a full refresh and still be wrong (`dup_same_load`; 1 random history). If the copy arrives late, the incremental table keeps one copy and a full refresh would keep two, so "incremental = full refresh" fails in the opposite direction (`dup_later`).
- **Tests catch it.** In 15 of 20 random histories a duplicate was delivered. The repository's `unique` test on `inlet_orders.order_id` failed in all 15 and in none of the others. The `unique` test on `orders` failed in the 7 where the duplicate reached the table.
- **What this means for the article.** Tests and proofs do different jobs. Assumption 1 is a fact about the data at run time, and a `unique` test checks it on every run. The proof covers everything the tests can't enumerate, as long as those assumptions hold. Assumption 2 (F13) is the one with no test.
- dbt matched the Lean model on every run, with duplicate rows counted.


## F15. Two cheap checks at the bay caught every wrong run; the periodic row-level check is still needed to find and repair the rows. Tested.
Experiment: `research/experiments/08_cheap_checks/` (Phase 8a).

- **Monthly totals catch almost everything.** Comparing order count and total by month between `orders` and `inlet_orders`, after every run, caught 127 of 129 runs where `orders` differed from a full refresh: late orders, ignored corrections, empty first loads, deleted orders and late-committed rows (F1, F7, F8, F12, F13). It raised no false alarm in 139 correct runs.
- **The miss is a cancellation.** A deleted order and the late order it hid (F13) had the same amount in the same month, so the totals matched. A check that the newest `ordered_at` matches the source caught it. Together the two checks caught all 129.
- **Cost.** On the full seeds (59,199 orders) each cheap check took about 80 ms, the row-level comparison about 1.2 s (15 times more). The row-level check stays periodic in the plan (D11): an aggregate says which month is wrong, not which rows, and it can be fooled by equal amounts.
- **Source row counts are a weak delete check.** "The source never shrinks" caught 2 of 22 histories with deletions, because new orders in the same load hide the drop. It should not be relied on.
- **A load-stamp check names the cause.** "Load timestamps only move forward" caught every straggler history at the load where it happened (13 of 13). Monthly totals also caught them, but only as "something is wrong".
- **What this means for the article.** The proofs say which promises the model relies on. The cheapest checks that cover those promises are two aggregate queries per run plus a periodic full comparison, not a test per failure mode.


## F16. In a 10-review trial, Claude recommended close to the ideal checks with or without the proofs; the proofs made its reviews precise and checkable, not much more complete. Tested (trial, 1 review per setup, preliminary).
Experiment: `research/experiments/09_claude_reviews/` (Phase 8b). Evidence and per-review scoring: `evidence/trial/`.

- **Recall was similar.** Over the four incremental variants, the reviews with the proofs named 12 of the 14 risks in the answer key and the reviews without them named 11. Both missed the cost of change detection (it reads both whole tables every run).
- **The proofs sharpened the check set.** With the proofs, the recommended checks matched the ideal set exactly for the watermark and ingestion-timestamp variants, including the cheap check that load timestamps only move forward. Without them the sets were smaller and twice left out the cheap check that names the cause (load stamps; empty or stuck table).
- **Every claim was traceable.** Each with-proofs review tied its risks to named theorems. All 17 names it cited exist, and the figures it quoted match the Lean examples. A person can check such a review against the proofs; the reviews without proofs can only be checked by re-deriving them.
- **Both found the swapped food and drink subtotals (F2)** when a new mart exposed them, by reading the SQL. The proofs did not help there, which is what their scope says.
- **Claude found four real risks the answer key lacks:** changes to columns change detection does not compare; late order items never refreshing loaded orders (all variants, outside the proofs by design); the first run of the ingestion-timestamp change failing on the existing table; and one future-dated order moving the watermark. The key is not edited after the fact; the gaps are recorded in the scoring.
- **Cost.** 10 reviews took 88 turns and about USD 1.00 equivalent on `claude-sonnet-5-5`, through the Claude Code GitHub Action.
- **What this means for the article.** If it holds in the full run: an AI reviewer gets most of the way without proofs, and the proofs turn its answer into one that names exactly which promise each check protects. That fits the angle that tests check the proofs' assumptions at run time.


## F17. In the full run (50 reviews), the proofs made a large difference: Claude found 67 of 70 answer-key risks with them and 47 of 70 without. Tested (5 reviews per setup).
Experiment: `research/experiments/09_claude_reviews/` (Phase 8b). Evidence and per-review scoring: `evidence/full/`. This supersedes the trial's reading of recall in F16.

- **Recall.** With the proofs, 67 of 70 key risks across the four incremental variants (96%). Without, 47 of 70 (67%). Every one of the 20 with-proofs reviews scored at least as well as its without-proofs pair.
- **Where the gap is.** Late orders, corrections and deletes under a watermark were found by every review in both setups. The difference is in three risks: the empty table that never fills (F8), found 13 of 15 times with the proofs and once without; the cost of change detection, 4 of 5 against 0 of 5; and, for the load-stamp variant, corrections and deletes the stamp does not fix.
- **Checks.** With the proofs the check sets were closer to the ideal set, notably the cheap check that load timestamps only move forward (4 of 5 against 2 of 5). Without them, no review of the load-stamp variant recommended a not-empty check. Neither setup recommended a wrong check; one with-proofs review added a duplicate `unique` test.
- **Every citation was real.** The with-proofs reviews cited 20 distinct theorem names; all exist, and the figures quoted match the Lean examples.
- **F2 again.** Both setups found the swapped food and drink subtotals in all 5 mart reviews, by reading the SQL. Outside the mart, the with-proofs reviews named F2 every time (from the proofs' list of what they don't cover); without proofs, 2 of 20 did.
- **The trial's gaps are now routine.** Unchecked columns in change detection, stale joined values, and the missing `loaded_at` on the existing table were found by every review in both setups. Late order items never refreshing loaded orders (outside the proofs by design) is still the strongest case for proving the joins next.
- **Caveat that matters for the article.** The answer key comes from the proofs, and the with-proofs reviews saw the theorem list with its named failure examples. Part of the gap is the proofs acting as a checklist of failure modes. That is a real benefit, but it should be described as such, not as the proofs making the model reason better. One scorer (Atlas), one model, one project.
- **Cost.** 50 reviews, 445 turns, about USD 3.96 equivalent (USD 1.98 per setup), on `claude-sonnet-5-5` through the Claude Code GitHub Action.
- **What this means for the article.** An AI reviewer without the proofs finds the failures everyone talks about (late rows, corrections, deletes). With the proofs it also finds the ones nobody thinks of (an empty table that never fills, the cost of a fix), and it says which promise each check protects. That supports the angle: the proof states the property once; the reviewer turns it into the few run-time checks that cover its assumptions.

## F18. On Opus, the proofs still helped, but less: 55 of 70 key risks with them and 39 of 70 without. A stronger model without the proofs found the stuck table that Sonnet missed. Tested (5 reviews per setup, `claude-opus-5-5`).
Experiment: `research/experiments/09_claude_reviews/` (Phase 8b, repeated on Opus, PR #14). Evidence and per-review scoring: `evidence/opus/`. The prompts, key and strict scoring rule are the same as F17. Only the model changed.

- **Recall, strict rule.** With the proofs, Opus found 55 of 70 key risks (79%). Without them, it found 39 of 70 (56%). On Sonnet the figures were 67 and 47. Every with-proofs review again scored at least as well as its without-proofs pair.
- **The stuck table is no longer a proofs-only finding.** Without the proofs, Opus named the empty table that never fills (F8) in 4 of 5 v1 reviews, and the NULL watermark in 4 of 5 v3 reviews. Sonnet without the proofs named it once in 15. Part of what F17 credited to the proofs, a stronger model finds on its own.
- **Opus scores lower than Sonnet partly because of how it frames scope.** It often puts deletes, and the empty table in v2 and v3, under `not_caught` as "pre-existing, not created by this PR". The strict rule scores those 0. Counting `not_caught` too, deletes are 20 of 20 in both setups, and the cost of change detection is 5 of 5 with the proofs against 1 of 5 without.
- **Where the proofs still made the difference:**
  - corrections that keep their old load stamp: 5 of 5 with, 1 of 5 without;
  - the cost of change detection: 5 of 5 with, 1 of 5 without, counting `not_caught`;
  - deletes kept as risks: 14 of 20 with, 8 of 20 without;
  - F2 outside the mart: 20 of 20 with, 4 of 20 without.
- **Checks.** No wrong or duplicate checks. No Opus review of the load-stamp variant recommended the cheap "load timestamps only move forward" check. On Sonnet, 4 of 5 with-proofs reviews did. For F2, Opus put the unit test on `orders`, where the bug is, rather than on the mart.
- **New risk found by every v3 review in both setups.** Under a load-stamp watermark, an order whose `ordered_at` is still in the future when it loads is hidden by the inlet. By the time it shows up, its stamp is behind the watermark, so it is lost for good. This was not in the answer key, and it is a real way that PR breaks.
- **Citations.** 20 distinct theorem names cited; all exist.
- **Cost.** 335 turns, about USD 11.41 equivalent (with proofs 6.45, without 4.96), about 2.9 times the Sonnet run.
- **What this means for the article.** "Proofs make AI reviews far more complete" holds on both models, but the size of the effect depends on the model. A cheaper model gains the most. A stronger model already finds some of the obscure failures and gains most on the load-stamp corrections and the cost. Write it as: the proofs raise the floor, and the gap narrows as the model gets stronger. The F17 caveats still apply: the key comes from the proofs, there is one scorer, and there is one project.

## F19. Changes to the joined tables never reach orders already loaded, and the Phase 4 proofs could not see it because of their own assumption. Verified (proved and tested).
Experiment 10 (`experiments/10_joins/`), proofs in `research/lean/GreatBay/Joins.lean` (Phase 8c).

- **The defect.** `orders` joins order items, products, supplies and locations, but its filter looks only at `ordered_at`. Once the watermark passes an order, nothing that happens in the other four tables reaches it. In dbt, with all 29 tests passing on every run:
  - **Late order items.** An order loaded before its items keeps NULL items, a NULL subtotal and a NULL `is_food_order` for good. The full refresh has 2 items, $16.00 and $4.26 of cost. A 3-day lookback catches items 2 days late and misses them after 5 more days of orders.
  - **A price rise** (JAF-002, $11 to $12): 4,980 orders differ from a full refresh, $5,483.00 of subtotal.
  - **A supply cost change**: 4,980 orders, $3,838.10 of order cost.
  - **A renamed store**: the table holds both names, 20,535 orders under "Brooklyn" and 2 under "Brooklyn Heights".
- **What it does not touch.** `order_total` comes from the source, so revenue from it is unaffected. Subtotals, item counts, the food and drink flags, cost and location names are affected.
- **Proved.** One incremental run equals a full refresh if and only if every order whose *joined* row is new or changed passes the `ordered_at` filter (`joined_run_correct_iff`). It is the F9 theorem applied to the output rows instead of the input rows. Items, prices and names change the joined row without moving `ordered_at`, so the filter cannot see them. Comparing every joined row with the target is always correct, at the cost of rebuilding every order's joins on every run.
- **Why Phase 4 missed it.** The Lean README's assumption 5 said the transform "cannot make them differ" because it runs on both paths. It ran on both paths on different inputs. The proofs were right about the model and the model left out the part that breaks. This is the risk of a specification no one has reviewed (the assumptions have since been reviewed, see `REVIEW.md`; the Lean files have not). The Phase 8b reviewers found it (G2) because they read the SQL, not the proofs.
- **A definition question for the price, cost and rename cases.** Should an order show the price when it was placed, or today's? A full refresh restates every order at today's price; the incremental table mixes the two, so it matches neither policy, and the next full refresh switches it silently. Late items have no such question: the full refresh is right.
- **Conformance.** dbt and the Lean model agree on 192 of 192 runs (48 generated and hand-written histories with late items, price rises and renames, both filters). In 98 of those runs the incremental table is wrong, and dbt matched the model's wrong table each time. Tested, not proved.
- **Cost.** `Joins.lean` is about 280 lines and 13 theorems, most of it the F9 proof made generic. It checks in about 1.6 s and was written in one session; every proof checked on the first build, after fixing a misplaced `omit` line and three linter warnings. No Mathlib.

## F20. A corrected `orders` is proved equal to a full refresh after every run, under five assumptions, and fixes every defect found here that meets them. Verified (proved and tested).
Experiment 11 (`experiments/11_corrected/`), proofs in `research/lean/GreatBay/Corrected.lean` (Phase 9).

- **The model.** Three changes to `orders.sql`: prices, supply costs and store names joined as of `ordered_at` from dbt snapshots (D9); orders reprocessed when they or any of their items were loaded at or after the table's newest load stamp; an empty table selects every order. One new test checks that no order is dated after it was loaded. The repo's `orders.sql` is unchanged; F2 is left in so the comparison isolates the incremental fixes.
- **Proved.** `corrected_always`: from an empty table, after any sequence of loads that meet five assumptions (load stamps move forward; items are only appended; no deletes; no backdated dimension changes or future-dated orders; one row per order), the incremental table equals a full refresh. Each assumption maps to a check: `stamps_forward`, the periodic reconciliation, the target-to-source check, the new future-date test, and the `unique` tests.
- **Tested in dbt.** Eight defect scenarios (late items twice, late order, correction, price rise, supply cost change, store rename, empty first run): the original model is wrong on all eight with 29 of 29 tests passing (from 1 order to all 59,201); the corrected model matches a full refresh on all eight, with 33 of 33 checks passing.
- **The assumptions carry weight.** Two negative controls break assumption 4. A backdated price change leaves the corrected model wrong on 385 orders ($425 of subtotal) and no test sees it; only the periodic reconciliation would. A future-dated order leaves 1 order wrong ($1.00), and the new test fails on every run. The proof predicted both.
- **D9 changes what a full refresh means.** With as-of joins a full refresh keeps history: the corrected full refresh has $718,207 of subtotal, the original's $723,691, because the original restates every past order at today's price. Teams adopting this should expect their historical numbers to move once.
- **Conformance.** dbt and the Lean model of the corrected model agree on 180 of 180 runs (45 histories). Caveat: most random histories that broke assumption 4 did not reach an order behind the watermark, so only 2 stale runs were compared, both in one hand-written history. Tested, not proved.
- **Out of scope.** Deletes (F13) and duplicates (F14) stay with the existing checks; the proof assumes neither. Floating point is not modelled. Supplies are not in the Lean model (they join like products).
- **Cost.** `Corrected.lean` is about 380 lines and 17 theorems and lemmas, built on `Joins.lean`, and checks in about 2.3 s. Written in one session; four errors on the first check, two of them examples that tested nothing. The corrected dbt build adds 3 snapshots and 1 test and keeps every order's dimension history.

## F21. A hash of each source row catches every deleted, dropped or corrected order in the tests, including the cases that cancel out in monthly totals. Verified (proved and tested).
Experiment 12 (`experiments/12_row_hash/`), proofs in `research/lean/GreatBay/Fingerprint.lean` (Phase 9b).

- **The change.** `inlet_orders` gets `row_hash`, a 64-bit hash of every source column except `loaded_at`; `orders` copies it at load time. The check compares the row count and the sum of `row_hash` between `orders` and `inlet_orders`, per month. `orders.sql` is unchanged.
- **Tested.** Over 46 histories (Experiment 08's 40 random histories plus 6 edge cases), the hash checks caught 97 of 97 wrong runs and all 40 wrong histories, with no false alarm in 87 right runs. `monthly_totals` (F15) caught 91 of 97. Two new edge cases pass both F15 checks: a deleted order hidden by a late order of the same amount in the same month, and two corrections of +$3.00 and -$3.00. The hash checks caught both.
- **It also says which rows.** Comparing row by row only in the months whose sums differ returned exactly the rows a full comparison returned, in 184 of 184 runs, at about a third of the cost at 10× volume.
- **Proved.** Same rows always give the same fingerprint (no false alarms). Rows kept after a delete, or rows dropped by the watermark, change the count and are caught whatever the hash. One row in place of another is caught if and only if the two hash differently. Two replacements can cancel when their hash sums agree (`two_swaps_can_cancel`): that is the remaining risk, stated as assumption H1 (about 2⁻⁶⁴ per comparison for a 64-bit hash), not proved away.
- **Cost.** About 1.3 to 1.6 times `monthly_totals`: 241 ms against 149 ms on 59,199 orders, 1.4 s against 1.1 s on 591,990. The full row-level check took 10.5 s at 10×, more than a full refresh (10.4 s).
- **A hash chain would not help here.** Each row storing the previous row's hash proves that a log we keep was not edited. A hard delete is an absence upstream, and a chain built over what arrives stays unbroken. It also breaks on every in-place update and forces serial loads.
- **Limits.** The hash covers `orders`' own source row, so changes in joined tables (F19) are not seen. Detection only; repair is not tested. DuckDB's `hash()` is not stable across versions; production should use `dbt_utils.generate_surrogate_key` (MD5 on every adapter) plus a small cross-database macro to turn it into a number for the sums (see the Experiment 12 README; not tested). The inlet must read the source's current state: with an append-only raw layer a delete never appears as a missing row.
- **Cost of the work.** `Fingerprint.lean` is about 100 lines, 6 theorems and 2 lemmas, and checked on the first try. One harness error: the first localization query compared order ids only, so it missed corrections; fixed before the full run.

## F22. Removing duplicates at L1 turns a stopped pipeline into a correct one, and a dbt check now stops a run when a row is stamped behind the watermark. Verified (proved and tested).
Experiment 13 (`experiments/13_dedup/`), proofs in `research/lean/GreatBay/Dedup.lean` (Phase 10a, after the independent review).

- **The change.** `inlet_orders` keeps each order's latest load (`qualify row_number() ... order by loaded_at desc = 1`). Two new checks run before `orders` and stop it on failure: two different rows of one order with the same `loaded_at`, and any new row stamped behind the newest stamp already seen (from an incremental `order_load_log`).
- **Proved.** One row per order whatever is loaded; with no conflicting versions, the kept row is exactly the latest load of its order; no order lost or invented. With the dedup, the corrected model's main theorem holds without assumption 5 for orders (`corrected_always_dedup`).
- **Tested, append-only raw layer.** An order delivered twice in one load, an order replayed the next day, and a correction sent as a new row: the Experiment 11 model fails `unique` and stops loading anything new (in the replay case from the second day on); with the dedup each equals a full refresh, 36 of 36 checks passing. Negative controls: two different versions with the same stamp fail the new test and stop the run; an order stamped two days behind is **silently missing with 33 of 33 checks passing** on the Experiment 11 model, and stops the run with the new check.
- **What it settles.** Of the five reviewed, assumption 5 is designed out for orders, and assumption 1 is now checked inside dbt on every run instead of by a Python script (F15).
- **What it opens.** An append-only raw layer, which the dedup is built for, hides hard deletes from F21's row hash: a deleted order is never a missing row. Deletes then need a tombstone from the loader or a periodic full extract. Item duplicates wait for item versions (Phase 10c). *Settled after review (D11):* loader delete markers are common (the reviewer), so a marker arrives as a new row and the dedup keeps it as the latest; a once-per-period re-extraction at the end of the settle window catches unmarked deletes.
- **Cost.** `Dedup.lean`, 273 lines, checks in a few seconds. One new model and two tests; the dbt build goes from 33 to 36 nodes. In research CI as its own job, with a broken copy (dedup removed) that must fail.

## F23. Dating snapshot versions by when the change was first seen designs out backdating: the 385 wrong orders go to 0, proved for any backdated source. Verified (proved and tested).
Experiment 14 (`experiments/14_first_seen/`), proofs in `research/lean/GreatBay/FirstSeen.lean` (Phase 10b, after the independent review and D10).

- **The change.** The snapshots of products, supplies and stores date each version by the loader's `loaded_at` instead of the source's `updated_at`. A new check, `assert_dims_loaded_at_forward`, fails a run when a dimension version is stamped at or before an order or item stamp seen in an earlier run.
- **Proved.** With versions dated by first-seen time, Experiment 11's assumption 4 follows from two checks that run on every load: no order dated after its load stamp, and dimension stamps that move forward (`asOf_of_firstSeen`). The corrected model then equals a full refresh after every run with backdating allowed in the source (`firstSeen_always`).
- **Tested.** The backdated price rise that left 385 orders ($425 subtotal) wrong under Experiment 11 leaves 0 with first-seen dating, 35 of 35 checks passing. Two controls (an on-time price rise, a store rename) stay at 0. Negative controls: a price row stamped behind orders already loaded leaves 276 orders wrong and the new check fails on that load; rebuilding the snapshots from the current source moves history for 4,982 orders.
- **What it settles.** Of the five reviewed, assumption 4 is designed out: D10 is now how the model behaves. A change applies from when it was first seen, and an order placed earlier the same day keeps the old price.
- **What it opens.** The snapshot must never be rebuilt; no per-run check is guaranteed to see a rebuild. The new check runs after `orders` instead of blocking it. Adjustment records and the closed-period scenario (D10, D11) are the second half of Phase 10b. Phases 10a and 10b are tested on separate copies of the Experiment 11 model; the proofs compose, the dbt projects are not merged yet.
- **Cost.** `FirstSeen.lean`, about 180 lines, checks in a few seconds. One new model and one test; the dbt build goes from 33 to 35 nodes. In research CI as its own job, with a broken copy (snapshots back on `updated_at`) that must fail.

## F24. With adjustments and a period close, a closed month's revenue cannot change silently: late changes either land as adjustments or are flagged, and a missed delete marker is caught at the settle point. Verified (proved and tested).
Experiment 15 (`experiments/15_settle/`), proofs in `research/lean/GreatBay/Settle.lean` (Phase 10b, second half; D10, D11).

- **The change.** Corrections to past orders are separate `adjustments`, dated when booked; `revenue_by_month` adds them to orders by month. Two checks: a closed period's orders count and total must match what was recorded at close; a period in its settle window must match a re-extract from the source row by row.
- **Proved.** A closed period's revenue never changes while its orders are unchanged and adjustments are booked later (`closed_period_stable`), and it is unchanged exactly when its orders total is (`stable_iff_orders_total`), so the closed-period check is the revenue-drift check.
- **Tested.** A +$6.36 correction booked as an adjustment after August closed: every check passes, August stays at $108,687.94 and September carries the $6.36. The same correction applied to the order: the closed-period check fails. An August order hard-deleted with no marker: every per-run check passes, and the settle check finds exactly that order. With the closed-period check removed (CI's broken copy), the late change goes unflagged.
- **What it settles.** The reviewer's "historicals should not drift" holds for closed periods, and D11's settle point is the backstop for missed delete markers (assumption 3).
- **What it opens.** Closed periods are checked by count and total, which two cancelling changes would pass; the F21 row hash per month would close that. The check flags a late change but a person books the adjustment. Phases 10a, 10b and this experiment are tested on separate copies of the Experiment 11 model.
- **Cost.** `Settle.lean`, about 100 lines. Two models and two tests; the build goes from 33 to 37 nodes. In research CI as its own job, with a broken copy that must miss the late change.

## F25. With item status and restamped item versions, refunds, returns and edits reach the order and the model still equals a full refresh. Proved, and tested in research CI.
Experiment 16 (`experiments/16_items/`), proofs in `research/lean/GreatBay/Items.lean` (Phase 10c, after the independent review).

- **The finding behind it.** Experiment 11's corrected model already reselects an order when an item is restamped, but it reads no status: a refunded item stays in the order's count, subtotal and cost, and a full refresh agrees, so no comparison or test notices. Measured: after a refund, exp11-b still shows 2 items and a $16.00 subtotal, every check passing.
- **The change.** Items carry a status. Counts, subtotals and cost use active items only; the order's stamp still covers every item, so a refund reselects the order.
- **Proved.** "Items are only appended" (assumption 2) is replaced by: items change in place by restamped versions on the same order, and are removed by status, never hard-deleted. Under that rule the model equals a full refresh after every run (`items_step`, `items_always`). An edit that keeps its old stamp is never picked up (`edit_unstamped_missed`).
- **Tested** (research CI, run 50500031213, PR #25). Refund: exp11-b drops to 1 item, $5.00 subtotal, $1.75 cost, equal to a full refresh. Edit: cost follows the new product ($4.26 to $2.96), equal to a full refresh. Both negative controls differ from a full refresh by one row, as predicted: the unstamped edit keeps the old $4.26 cost, and the hard-deleted item is still counted (2 items, $16.00 against 1, $5.00). The broken copy without the status filter counts the refunded item on both sides (2 items, $16.00), so incremental and full refresh agree on the wrong number.
- **What it settles.** Of the five reviewed, assumption 2 is designed out. What remains are loader rules shared with orders: restamp a change, mark a removal. The settle-point re-extract (D11) is the backstop when they break.
- **What it opens.** The settle check compares orders, not items; an item-level re-extract would catch unstamped edits and hard-deleted items directly. Item duplicates are not deduplicated. Phases 10a–10c each run on their own copy of the Experiment 11 model.

## F26. In a trial with nobody steering, Claude decided when a proof was needed, then proved or broke each incremental model, and every flaw it found was one this research had found by hand. Early signal (one run per task).
Experiment 17 (`experiments/17_ai_proofs/`), trial of 16 runs on 2026-12-19 (D12).

- **Reviewer:** 5 of 5 decisions right, including both controls.
- **Prover:** fixed claim, 2 proved under stated assumptions and 1 failing case; AI-written claim, 3 failing cases. 10 to 43 turns, $0.11 to $0.74 a run.
- **Agreement:** on every task, a proof's assumptions exclude exactly the case the other run used to break the model (tied or backward load stamps, backdated prices).
- **Found:** the strict-`>` boundary (F9/F10), late items frozen by add-only selection (F19), backdated prices restating history (F23), the swapped subtotals (F2); proposed fixes match the ones chosen, including D10.
- **Limits:** flaws not reproduced in dbt on the authors' code; a fixed-claim failing case is an example, not a disproof; one run each.

## F27. In five runs per task, Claude ended every proof attempt with a checked Lean result: 12 proofs and 18 disproofs out of 30. Every flaw it found was one this research had found by hand, and two "proofs" assumed away a known bug.
Experiment 17 five-run round (`experiments/17_ai_proofs/`), 80 runs on 2026-12-20 (D13).

- **Reviewer:** 25 of 25 decisions right, including all 10 control reviews.
- **Prover, fixed claim:** 7 proved, 8 refuted (prices 0/5 proved). **AI-written claim:** 5 proved, 10 refuted. No run unfinished; every refutation is a Lean disproof.
- **Found:** empty first run (F8), strict-`>` boundary (F9/F10), late items (F19), backdated prices (F23), swapped subtotals (F2).
- **Caveat on proofs:** 2 of 3 refunds own-claim proofs assumed a non-empty table, the case the other 2 refunds runs used to refute the same model. A proof needs a person to check its claim.
- **Caveat on verdicts:** one prover reported `not_proved` for what Lean checked as a complete disproof; the score comes from `#print axioms`, not the prover.
- **Prices:** the authors' frozen prices match D10 on incremental runs; the refutation is that a full refresh restates them, which F23 designs out.
- **Cost:** $4.46 for the 15 own-claim prover runs ($0.11 to $0.73 a run); the other 65 not totalled.
- **Human verdicts (the judge, 2026-12-21):** of the 18 AI-written claims (trial and round), 8 Accept, 8 Accept with a note, 2 Reject. Rejected: refunds R2 and R3, the two proofs that assumed a non-empty table, so 1 of 3 refunds own-claim proofs stands. Every disproof was judged a fair reading of its task. Prices: the task's two rules (price at order time, past revenue stops moving) clash when a change is backdated; D10 settles it, but the task description did not say so.
- **Limits:** one judge, on a brief Atlas wrote; flaws not reproduced in dbt on the authors' code; own-claim column scored by hand after a scorer bug (fixed); one model.
