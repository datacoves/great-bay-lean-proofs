# Experiment 07: deleted orders and duplicate orders (Phase 7)

The Phase 4 proofs assume one row per order (assumption 1) and no deletions (assumption 2). This experiment breaks each assumption on purpose, using the repository's filter, and records three things: what dbt does, what the Lean model does, and which tests notice.

## Setup

The project is copied; `orders.sql` in the repo is unchanged. The copy adds the two reconciliation tests from Experiments 02 and 03: presence (every source order reaches `orders`) and value (amounts match). After the last load of each history, `dbt test` runs on `inlet_orders` and `orders`, which is 9 tests. These include the existing `unique` tests on `order_id` in both models.

The histories are the same as Experiments 05 and 06 (12 orders, 4 loads, late arrivals and corrections; seeds 2000 to 2019). A separate random stream adds:

| Scenario | What happens upstream |
|---|---|
| deletes | About 20% of orders are hard-deleted from `raw_orders`, 1 to 15 days after they arrive (a cancelled order purged upstream) |
| duplicates | About 15% of orders are delivered a second time, 1 to 15 days later, as an exact copy of the `raw_orders` row (at-least-once delivery). Order items are not duplicated |

There are also 2 hand-written cases per scenario. The Lean reference (`conform`) runs every history, and tables are compared row by row as multisets, so duplicates count.

## Run

```
cd research/lean && lake build conform
cd ../../transform
DBT_PROFILES_DIR=. python ../research/experiments/07_deletes_duplicates/run.py
```

Settings: `EXP07_TRIALS` (default 20) and `EXP07_SCENARIOS` (comma-separated subset). The script resumes from `evidence/results.json`; delete it to start over.

## Results

Evidence: `evidence/results.json`. The findings are recorded as F13 and F14 in `research/FINDINGS.md`.

**dbt vs Lean:** 176 of 176 runs agree, including duplicate rows.

**Deletes (F13).**
- In 12 of 20 random histories, the final table still holds orders the source no longer has: 17 orders, 295.74 too much revenue.
- In 4 of those 12, all 9 tests pass.
- In the other 8, the tests that fail are reacting to other defects in the same history (late orders, ignored corrections), not to the deleted orders.

| Hand-written case | Result | Tests failing |
|---|---|---|
| Old order deleted after loading | still counted, 6.36 too much | none of 9 |
| Newest order deleted, then a late order a day older than it arrives | deleted order kept *and* the late order dropped, because the deleted row still holds the watermark | presence test (it sees the dropped order, not the deleted one) |

**Duplicates (F14).**
- In 15 of 20 random histories a duplicate was delivered. The existing `unique` test on `inlet_orders` failed in all 15, and in none of the other 5.
- In 7 of the 15 the duplicate also reached `orders`, and its `unique` test failed too.
- In 1 history the incremental table equals a full refresh, and both count an order twice.

| Hand-written case | Result | Tests failing |
|---|---|---|
| Delivered twice in the same load | both copies in `orders`; equals a full refresh | `unique` on `inlet_orders` and on `orders` |
| Old order delivered again later | incremental keeps 1 copy, a full refresh would keep 2 | `unique` on `inlet_orders` |

In 3 random histories (seeds 2009, 2011, 2014) nothing was loaded before the first run, so the table stays empty (F8) in both scenarios.

dbt run time: 25 to 39 s per history (throttled sandbox CPU), about 23 minutes in total.
