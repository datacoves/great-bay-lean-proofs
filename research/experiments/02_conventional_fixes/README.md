# Experiment 02: conventional fixes for the late-arriving order

Tests two common fixes against the defect reproduced in Experiment 01 (finding F1). Results are findings F5 and F6 in `research/FINDINGS.md`.

- **Lookback window:** the incremental filter reprocesses the last 3 days before the watermark: `where ordered_at >= (select max(ordered_at) - interval 3 day from {{ this }})`.
- **Reconciliation test:** a singular dbt test that fails with one row per order present in `inlet_orders` but missing from `orders`.

## Run
From the repo root, with Python 3.12:

```bash
python -m venv .venv && . .venv/bin/activate
pip install -r requirements.txt
cd transform
export DBT_PROFILES_DIR=.
dbt deps
python ../research/experiments/02_conventional_fixes/run.py            # all four scenarios
python ../research/experiments/02_conventional_fixes/run.py lookback   # one scenario
```

Each scenario runs on its own copy of the dbt project under `output/<scenario>/project/`. The repo's `transform/models/L2_bays/orders.sql` is never modified. The script writes `output/results.json` and `output/logs.txt`; the DuckDB files and project copies in `output/` are not committed. Committed copies (ANSI colour codes removed) are in `evidence/`.

## What each scenario does
1. Fresh database: `dbt seed`, then `dbt build --exclude resource_type:seed`. The watermark is then 2017-08-31 19:32.
2. Inserts batch 2 into the raw tables, with items:
   - `exp02-ontime`: 2017-09-01 09:15 (after the watermark)
   - `exp02-late-2d`: 2017-08-29 19:00 (2 days before the watermark)
   - `exp02-late-11d`: 2017-08-20 12:00 (11 days before the watermark)
3. Copies the database. Incremental `dbt build` on the original, `dbt build --full-refresh` on the copy as the reference.
4. Records which batch-2 orders reached `orders`, the test results, and what is missing against the full refresh.

| Scenario | Incremental filter | Reconciliation test |
|---|---|---|
| `original` | unchanged | no |
| `original_recon` | unchanged | yes |
| `lookback` | 3-day lookback | no |
| `lookback_recon` | 3-day lookback | yes |

## Recorded result (2026-12-11)

| Scenario | On time | 2 days late | 11 days late | Missing vs full refresh | Incremental build |
|---|---|---|---|---|---|
| `original` | loaded | dropped | dropped | 2 orders, 33.92 | 29 of 29 pass |
| `original_recon` | loaded | dropped | dropped | 2 orders, 33.92 | reconciliation test fails (2 rows); `customers` and its 3 tests skipped |
| `lookback` | loaded | loaded | dropped | 1 order, 22.26 | 29 of 29 pass |
| `lookback_recon` | loaded | loaded | dropped | 1 order, 22.26 | reconciliation test fails (1 row); `customers` and its 3 tests skipped |

Every baseline build and every full-refresh build passes all tests (29, or 30 with the reconciliation test). See `evidence/results.json`.
