# Experiment 13: duplicates removed at L1, load stamps checked on every run (Phase 10a)

The independent review (`research/REVIEW.md`): "assume duplicates get loaded", and keep `created_at`, `updated_at` and `loaded_at` distinct. The corrected model of Experiment 11 assumed one row per order (assumption 5) and that load stamps move forward (assumption 1), and checked neither inside dbt. This experiment moves assumption 5 into the model, with a proof, and adds a dbt check for assumption 1 that stops the run.

The repo's models are not changed. The changes live in `dedup/` and are applied on top of the Experiment 11 corrected model.

## The changes (`dedup/`)

| File | What it does |
|---|---|
| `inlet_orders.sql` | Adds `loaded_at` and keeps each order's latest load: `qualify row_number() over (partition by order_id order by loaded_at desc) = 1`. A replayed order or a correction sent as a new row leaves one row, the latest. Proved in `research/lean/GreatBay/Dedup.lean` |
| `assert_raw_orders_no_conflicting_versions.sql` | Fails when one order has two *different* rows with the same `loaded_at`. The dedup cannot tell which is current; exact copies are fine. Runs after `inlet_orders` and before `orders`, so a failure stops the run |
| `order_load_log.sql` | Incremental: every order and order-item row seen so far, with `first_seen_at`, the run that first saw it |
| `assert_loaded_at_forward.sql` | Assumption 1: every row first seen in this run is stamped at or after the newest `loaded_at` seen in earlier runs. `orders` depends on the log (`-- depends_on`), so a failure stops `orders` from being built rather than letting it go stale |

`assert_loaded_at_forward` replaces Experiment 08's `stamps_forward`, which ran in Python against a stored copy of the last load. Here the state lives in a dbt model, so the check runs in any dbt project.

Order items are not deduplicated here. They are handled with item versions in Phase 10c.

## What is proved (`research/lean/GreatBay/Dedup.lean`)

| Theorem | Statement |
|---|---|
| `latest_nodup` | After the dedup, one row per order, whatever was loaded |
| `latest_iff` | With no conflicting versions (the test above), a row is kept exactly when it is in the raw table and no row of its order was loaded later. This is what the `qualify` selects |
| `mem_ids_latest` | No order is lost or invented |
| `corrected_always_dedup` | The corrected model's main theorem with assumption 5 for orders discharged: when each load's orders go through the dedup, the table equals a full refresh after every run under assumptions 1 to 4 alone |
| `replay_one_row`, `correction_latest` | Examples, checked by evaluation |

Standard axioms only. The file is 273 lines. It checked after one round of fixes: the first check had a tactic Lean core doesn't have (`tauto` needs Mathlib), two simplification mismatches, one branch of `keep_max` written with the wrong substitution, and two examples whose expected order of rows was wrong (Atlas had guessed the output order instead of working it out).

## Results (`run.py`)

The raw table is append-only, as the reviewer describes real loaders: a replay or a correction arrives as a new row. Each scenario runs on the Experiment 11 corrected model as it is, and with the changes above. The final incremental table is compared with a full refresh of the same data, using Experiment 11's harness.

| Scenario | Corrected model (Experiment 11) | With the L1 dedup and checks |
|---|---|---|
| `dup_same_load`: an order delivered twice in one load | `unique_inlet_orders_order_id` fails on every run; `orders` and 11 more checks are skipped, so nothing new is loaded | Equal to a full refresh; 36 of 36 checks pass |
| `dup_replayed`: an order sent again, unchanged, the next day | First run fine; from the replay on, `unique` fails and `orders` stops updating (the next day's order is never loaded) | Equal to a full refresh; 36 of 36 pass |
| `correction_appended`: a correction sent as a new row ($18.02 → $24.38) | `unique` fails; the correction and the next day's order are never loaded | Equal to a full refresh; the order shows $24.38; 36 of 36 pass |
| `conflicting_tie` (negative control): two different versions of one order, same `loaded_at` | `unique` fails, `orders` skipped | `assert_raw_orders_no_conflicting_versions` fails and `orders` is skipped, as intended |
| `stamp_behind` (negative control): a new order arrives on day 3 stamped as day 1 | **1 order silently missing; 33 of 33 checks pass** | `assert_loaded_at_forward` fails (the order and its 2 items) and `orders` is not built for that run |

What this shows:
- **Before:** duplicates were caught (F14), but catching them stopped the pipeline. A single replayed row froze `orders` until someone cleaned the raw table.
- **After:** replays and corrections sent as new rows are absorbed, and the result equals a full refresh.
- **The one case the dedup cannot settle** (two different versions with the same stamp) is named by its own test and stops the run.
- **A row stamped behind the watermark** was silent before (F12). It now stops the run. The two `stamp_behind` rows that differ from a full refresh are the blocked run's orders. They load once the loader re-stamps the row; the check does not repair anything.
- **Blocking, not warning, is a choice.** A team could make these checks warnings instead, at the cost of stale rows until someone acts.

Evidence: `evidence/results.json`, `evidence/logs.txt` (each dbt command with its per-check results and summary).

## Research CI

Job "Duplicates and load stamps (Experiment 13)" runs the five scenarios on the dedup model, and checks each behaves as above (`research/ci/check_dedup.py`). A broken copy with the `qualify` line removed must be caught; in the sandbox it was (`unique_inlet_orders_order_id` fails on `dup_same_load`).

## Not covered

- **Deletes and an append-only raw layer conflict.** F21's row hash needs the raw layer to show the source's current state; this experiment's raw layer is append-only. With append-only raw, a hard delete never shows as a missing row. Either the loader sends a tombstone (a delete marker) or a periodic full extract. Open for Phase 10.
- Item duplicates and item changes (Phase 10c).
- Snapshot dating (Phase 10b, D10).

## Environment note

The sandbox's default Python had dbt 1.11 and DuckDB 1.5, not the pinned versions, and could not read the database dbt wrote. The runs used a virtual environment built from `requirements.txt` (dbt-core 1.12.8, dbt-duckdb 1.11.1, DuckDB 2.0.1).

Run from `transform/` (after `dbt deps`): `python ../research/experiments/13_dedup/run.py [scenario ...]`. Settings: `EXP13_MODELS`, `EXP13_EVIDENCE`, `EXP13_MUTATE=noqualify`.
