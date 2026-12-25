# Experiment 11: the corrected `orders` model, proved and tested (Phase 9)

Experiments 01 to 10 found the ways the repo's incremental `orders.sql` drifts from a full refresh while all 29 tests pass. This experiment builds a corrected model, proves it right in Lean (`research/lean/GreatBay/Corrected.lean`), and runs every defect scenario against both models.

The repo's `orders.sql` is not changed. The corrected model lives in `corrected/`.

## The corrected model (`corrected/`)

Three changes, one per kind of defect:

1. **As-of joins (decision D9).** An order shows the price, supply cost and store name in effect when it was placed. `products`, `supplies` and `stores` are snapshotted (`snapshots/snap_*.sql`, timestamp strategy on `updated_at`), and `orders` joins each one on `ordered_at >= dbt_valid_from and (dbt_valid_to is null or ordered_at < dbt_valid_to)`. A full refresh then reproduces the same history instead of restating every order at today's price (F19).
2. **Select by load stamp, including the items' stamps.** Raw orders and order items carry `loaded_at`. A run reprocesses every order whose own stamp, or any of its items' stamps, is at or after the newest stamp already in the table. Late items (F19), late orders (F1, F5) and corrected orders (F7) are all picked up.
3. **An empty table selects every order** (F8).

Plus one test, `assert_orders_not_future_dated.sql`: no order is placed after it was loaded. It checks part of the proof's assumption 4.

The food and drink subtotal swap (F2) is left in on purpose, so the comparison isolates the incremental fixes. The price rises below therefore show up in `subtotal_drink_items`.

Out of scope, and still covered by the existing checks: deleted orders (F13, the periodic target-to-source check) and duplicated orders (F14, the `unique` tests). The proof assumes neither happens.

The corrected build runs 33 checks (3 snapshots, the models and 21 data tests) where the original runs 29.

## What is proved

`corrected_always`: from an empty table, after any sequence of loads that meet five assumptions, the incremental table equals a full refresh of the latest load. The assumptions, each with what checks it:

| # | Assumption | Checked by |
|---|---|---|
| 1 | Load stamps move forward, for orders and order items | `stamps_forward` (F15) |
| 2 | Order items are only appended | The periodic row-level reconciliation |
| 3 | Orders are never deleted | The periodic target-to-source check (F13, D11) |
| 4 | Dimension changes are not backdated, and no order is dated in the future | `assert_orders_not_future_dated`; backdating only by the periodic reconciliation |
| 5 | One row per order | The existing `unique` tests (F14) |

Details, all theorems and the cost are in `research/lean/README.md`.

## Part 1: original vs corrected (`run.py`)

Each scenario runs on both models with the same raw data: seed, build, then one or more batches, each followed by an incremental `dbt build` of snapshots, models and all tests. A copy of the final database is fully refreshed, and `orders` is compared on every column.

| Scenario | What happens | Original: rows differing from a full refresh | Corrected | Tests (last run) |
|---|---|---|---|---|
| `late_items` | An order is loaded before its items; a later order moves the watermark | 1 (2 items, $16.00 subtotal, $4.26 cost) | **0** | original 29/29 pass; corrected 33/33 |
| `late_items_5d` | The same, with 5 more days of orders first | 1 (same) | **0** | 29/29; 33/33 |
| `late_order` | An order arrives after a later one was loaded (F1) | 1 missing ($18.02 order total) | **0** | 29/29; 33/33 |
| `correction` | An order already loaded is corrected (F7) | 1 ($6.36 order total) | **0** | 29/29; 33/33 |
| `price_change` | JAF-002 rises from $11 to $12 on 2017-09-02 | 4,980 ($5,483 subtotal) | **0** | 29/29; 33/33 |
| `supply_cost_change` | Every JAF-002 supply costs 10 cents more | 4,980 ($3,838.10 order cost) | **0** | 29/29; 33/33 |
| `location_rename` | Brooklyn becomes Brooklyn Heights | 20,535 (the table holds both names) | **0** | 29/29; 33/33 |
| `empty_first_run` | The first build sees no orders (F8) | all 59,201 missing | **0** | 29/29; 33/33 |
| `backdated_change` (negative control) | The price rise is dated 2017-08-15, before orders already loaded: breaks assumption 4 | 4,980 ($5,483) | **385 ($425 subtotal)** | 29/29; 33/33 |
| `future_dated` (negative control) | An order dated 2017-09-05 is loaded on 09-01; a later load moves the watermark past it; the price changes on 09-03: breaks assumption 4 | 4,983, and 2 later orders missing | **1 ($1.00 subtotal)** | 29/29; **`assert_orders_not_future_dated` fails** on every run (28 pass, 1 error, 4 skipped) |

What the table shows:
- On every scenario that meets the assumptions, the corrected model equals a full refresh. The original is wrong on all eight, with every test passing.
- **D9 is visible in `price_change`.** In the corrected table, an order placed on 2017-09-01 keeps the $11 price ($16.00 subtotal) and one placed on 09-02 gets $12 ($17.00). The original shows $17.00 for both. The corrected full refresh totals $718,207 of subtotal against $723,691 for the original's, because the original's full refresh restates every past order at today's price.
- **The negative controls fail as the proof says they must.** When assumption 4 breaks, the corrected model goes stale on exactly the orders the broken assumption touches. A backdated change is not caught by any test (only the periodic reconciliation would see it). A future-dated order is caught by the new test on the run it arrives.
- The original model is hurt much more by the future-dated order than the corrected one: the order moves its `ordered_at` watermark to 2017-09-05, so the next two orders are dropped (G4).

The first version of `future_dated` loaded the future order in the same batch as the price change. The `>=` filter re-selected it and the scenario showed nothing; it now uses a later load to move the watermark first.

Run from `transform/` (after `dbt deps`): `python ../research/experiments/11_corrected/run.py [scenario ...]`. Evidence: `evidence/results.json`, and `evidence/logs.txt` (each dbt command with its per-check results and summary; the full log is written to `output/`, which is not committed).

## Part 2: dbt vs the Lean model (`conform_corrected.py`)

The Lean reference `conformC` (`research/lean/MainC.lean`) runs `Corrected.incRun`, the definition `corrected_always` is about. Each history goes through dbt (`dbt snapshot`, then `dbt run -s orders`, per load) and through `conformC`, and the two `orders` tables are compared on order id, `ordered_at`, `order_total`, item count, subtotal, store name and `loaded_at`. `order_cost` is not compared; supplies are not in the Lean model.

Histories: 5 hand-written (late items, late items after two loads, a correction, a price rise with a rename, a backdated change), 20 random histories that meet the assumptions (`forward_*`), and 20 that may backdate a price change (`backdated_*`).

**dbt vs Lean: 180 of 180 runs agree** (45 histories, 4 runs each, 1,161 rows; every dbt run succeeded).

- In the histories that meet the assumptions, no run was stale: dbt and Lean both equal a full refresh.
- 13 histories broke assumption 4. Only 2 runs went stale, both in `edge_backdated`, and dbt matched Lean's stale table both times.
- **Caveat.** In most of the random backdated histories the backdated change did not reach an order behind the watermark. In `backdated_4001`, `4002`, `4006`, `4007` and `4013`, the affected order's stamp equalled the watermark, so `>=` re-selected it and nothing went stale. Most of the evidence that dbt and Lean go stale together comes from one hand-written history.

Run from `transform/` after `lake build conformC` in `research/lean`: `python ../research/experiments/11_corrected/conform_corrected.py`. Evidence: `evidence/conformance.json`.
