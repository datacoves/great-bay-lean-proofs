# Experiment 03: corrections to orders already loaded

Experiment 02 (finding F6) showed that a source-to-target reconciliation test catches orders that never reach `orders`. It was expected to miss a different case: the source re-states an order that was already loaded (same id, same `ordered_at`, new amounts). This experiment tests that case. The result is finding F7 in `research/FINDINGS.md`.

## Run
From the repo root, with Python 3.12:

```bash
python -m venv .venv && . .venv/bin/activate
pip install -r requirements.txt
cd transform
export DBT_PROFILES_DIR=.
dbt deps
python ../research/experiments/03_corrections/run.py            # all four scenarios
python ../research/experiments/03_corrections/run.py lookback   # one scenario
```

Each scenario runs on its own copy of the dbt project under `output/<scenario>/project/`. The repo's `transform/models/L2_bays/orders.sql` is never modified. The script writes `output/results.json` and `output/logs.txt`; the DuckDB files and project copies in `output/` are not committed. Committed copies (ANSI colour codes removed) are in `evidence/`.

## What each scenario does
1. Fresh database: `dbt seed`, then `dbt build --exclude resource_type:seed`. The watermark is then 2017-08-31 19:32.
2. Batch 2 in the raw tables:
   - one new order, `exp03-ontime`, at 2017-09-01 09:15 (moves the watermark on)
   - two corrections to orders already loaded, each re-stated from 4.24 to 10.60 (subtotal 4.00 to 10.00, tax 0.24 to 0.60):
     - `efe77d2d…` placed 2017-08-30 07:00, 1.5 days before the watermark
     - `930d6f58…` placed 2017-07-31 07:00, 31 days before the watermark
3. Copies the database. Incremental `dbt build` on the original, `dbt build --full-refresh` on the copy as the reference.
4. Records each corrected order's `order_total` in `orders`, the test results, and the revenue difference against the full refresh.

| Scenario | Incremental filter | Extra tests |
|---|---|---|
| `original` | unchanged | none |
| `original_tests` | unchanged | presence test (Experiment 02) and value test |
| `lookback` | 3-day lookback | none |
| `lookback_tests` | 3-day lookback | presence test and value test |

The **value test** (`reconcile_order_amounts_to_source`) fails with one row per order whose `order_total` or `tax_paid` in `orders` differs from `inlet_orders`.

## Recorded result (2026-12-11)

| Scenario | Correction 1.5 days back | Correction 31 days back | Revenue short vs full refresh | Incremental build |
|---|---|---|---|---|
| `original` | ignored (4.24) | ignored (4.24) | 12.72 | 29 of 29 pass |
| `original_tests` | ignored | ignored | 12.72 | presence test passes; value test fails (2 rows); `customers` and its 3 tests skipped |
| `lookback` | applied (10.60) | ignored (4.24) | 6.36 | 29 of 29 pass |
| `lookback_tests` | applied | ignored | 6.36 | presence test passes; value test fails (1 row); `customers` and its 3 tests skipped |

The order count is right in every scenario (59,200), so any test that compares counts or checks presence passes. Every baseline and full-refresh build passes all tests (29, or 31 with the extra tests). See `evidence/results.json`.
