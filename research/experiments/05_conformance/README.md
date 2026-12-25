# Experiment 05: does dbt behave like the Lean model? (Phase 5)

Phase 4 proved theorems about a Lean model of `orders.sql`. This experiment tests whether the real dbt model, run on DuckDB, produces the same tables as that model. It is evidence on the inputs tried, not a proof.

## Method

- **Lean reference.** `research/lean`, executable `conform` (`Main.lean`). It runs the same `incRun` definition the theorems are about, over a sequence of source snapshots. The first run is dbt's initial build, so its result is the first snapshot itself.
- **dbt side.** A copy of the dbt project for each scenario: `original` (the repository's filter) and `lookback` (3 days). Orders are delivered in 4 batches (September 2017, cut at days 8, 16, 24 and 31), and dbt runs `orders` after each batch.
- **Inputs.**
  - 50 random histories per scenario (seeds 2000 to 2049). Each has 12 orders, 30% late by 1 to 15 days, and 20% corrected later.
  - 3 hand-written edge cases: an empty first batch; orders exactly 3 days and 3 days plus 1 second behind the watermark; corrections 1 and 9 days behind it.
- **Comparison.** After every run, both tables are compared as sets of (order id, `ordered_at` in epoch seconds, `order_total` in cents). dbt stores `order_total` as a 4-byte FLOAT, so it is rounded to cents before comparing.

Run from `transform/` after `cd research/lean && lake build conform`:

```
python ../research/experiments/05_conformance/run.py      # EXP05_TRIALS=50 for this run
```

## Results (`evidence/results.json`)

| | Original | 3-day lookback |
|---|---|---|
| Histories | 53 | 53 |
| Runs compared | 212 | 212 |
| **Runs where dbt and Lean agree** | **212** | **212** |
| Runs where the incremental table already differed from a full refresh | 99 | 87 |
| Random histories that end different from a full refresh | 43 of 50 | 40 of 50 |

- **All 424 runs agree, including the 186 where the incremental table had already gone wrong.** dbt and the model lose the same orders and keep the same stale amounts.
- **Edge cases.**
  - Empty first batch: both stay empty, for both filters (F8).
  - Boundary: the lookback keeps the order exactly 3 days back and drops the one 1 second further back, in dbt and in Lean. This confirms that the filter's `>=` and the model's `≤` match.
  - Corrections: the lookback picks up the correction 1 day behind the watermark and misses the one 9 days behind. The original filter misses both.
- **No dbt run failed** (`evidence/logs.txt`).

## What this does and does not show

- It supports the model's assumptions on these inputs: delete+insert run semantics, the NULL watermark, and whole cents surviving the FLOAT column. So the Phase 4 theorems apply to the real model, not just the Lean one, as far as these tests reach.
- **It is tested, not proved.** 106 small histories of 12 orders each, in one time zone, on DuckDB only. Nothing here covers other warehouses, other dbt versions, concurrent runs, deletions, or amounts large enough for FLOAT rounding to matter.
- F2 (swapped subtotals) is outside both the model and this comparison.

## Cost (this sandbox)

- dbt: 384 s (original) and 1,608 s (lookback) for the 212 runs each. The sandbox CPU was throttled for most of the lookback scenario: a history took about 4 s unthrottled and 25 to 38 s throttled. These times measure the sandbox, not dbt.
- Lean reference: 3.8 s and 14.2 s in total, including process start-up. It is affected by the same throttling.
