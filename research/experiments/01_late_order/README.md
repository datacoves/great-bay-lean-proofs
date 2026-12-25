# Experiment 01: late-arriving order

Reproduces finding F1 (see `research/FINDINGS.md`).

## Run
From the repo root, with Python 3.12:

```bash
python -m venv .venv && . .venv/bin/activate
pip install -r requirements.txt
cd transform
export DBT_PROFILES_DIR=.
dbt deps
python ../research/experiments/01_late_order/run.py
```

The script writes `output/results.json` (metrics) and `output/logs.txt` (full dbt output). The DuckDB files it creates in `output/` are not committed.

## What it does
1. Fresh database: `dbt seed`, then `dbt build --exclude resource_type:seed`.
2. Inserts batch 2 into the raw tables: one order after the watermark, one order dated 2017-08-20 (before the watermark of 2017-08-31 19:32), with their items.
3. Copies the database.
4. Original database: incremental `dbt build` (orders and everything downstream, plus all tests).
5. Copy: `dbt build --full-refresh` on the same data.
6. Compares order counts, revenue, August 2017 figures and the affected customer.

The SQL under test is the unmodified `transform/models/L2_bays/orders.sql` from baseline `a0d38e2`.

## Recorded result (2026-12-10)
Incremental and full-refresh builds both pass 29 of 29 tests. The incremental table is missing the late order: 1 order and 22.26 revenue short, all in August 2017. See `evidence/results.json`.
