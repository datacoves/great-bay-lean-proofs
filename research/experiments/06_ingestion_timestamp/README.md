# Experiment 06: an ingestion-timestamp filter (Phase 7)

The usual fix for late orders is to pick up new rows by when they were **loaded**, not when they were **ordered**. The plan listed it in Phase 3, but it was never tested. This experiment tests it.

## Prediction from the proofs

`run_correct_iff` (F9) holds for any filter. With a load stamp, it says one run equals a full refresh **if and only if every new or changed row is stamped at or after the target's newest stamp** (`ingest_correct_iff`, `research/lean/GreatBay/Ingest.lean`). So the fix is exactly as good as the loader's timestamps. The experiment checks three loader behaviours against that prediction.

## Setup

On a copy of the project (`orders.sql` and `inlet_orders.sql` in the repo are unchanged):

- `raw_orders` gets a `loaded_at` column, and `inlet_orders` passes it through.
- The filter becomes `where loaded_at >= (select max(loaded_at) from {{ this }})`.

The same order histories as Experiment 05 (12 orders, 4 loads, late arrivals and corrections; seeds 2000 to 2019), plus 4 hand-written cases, under three loaders:

| Loader | How rows are stamped |
|---|---|
| monotonic | Each row is stamped when extracted and committed in the same load. A correction is restamped when reloaded |
| unstamped | As monotonic, but a correction updates the row in place and keeps its old `loaded_at` |
| straggler | As monotonic, but about 15% of rows are committed one load late with their extraction time (a slow or retried parallel job, replica lag) |

Every history also runs through the Lean reference (`conform`) with the timestamp read as `loaded_at`. dbt and the model are compared row by row after every run.

## Run

```
cd research/lean && lake build conform
cd ../../transform
DBT_PROFILES_DIR=. python ../research/experiments/06_ingestion_timestamp/run.py
```

Settings: `EXP06_TRIALS` (default 20) and `EXP06_LOADERS` (a comma-separated subset). The script resumes from `evidence/results.json`; delete it to start over.

## Results

Evidence: `evidence/results.json`. The findings are recorded as F12 in `research/FINDINGS.md`.

| Loader | dbt vs Lean, runs agreeing | Random histories differing from full refresh (excluding F8) | What went wrong (same histories) | Revenue short (same histories) |
|---|---|---|---|---|
| monotonic | 96 of 96 | 0 of 17 | nothing | 0 |
| unstamped | 96 of 96 | 10 of 17 | 12 corrections ignored | 63.60 |
| straggler | 96 of 96 | 9 of 17 | 12 orders dropped | 204.58 |

In 3 of the 20 random histories, nothing had been loaded before the first run. Under every loader the table then stays empty (F8): the timestamp filter does not fix F8.

Hand-written cases:

| Case | monotonic | unstamped | straggler |
|---|---|---|---|
| Empty first load | stuck empty (F8) | stuck empty (F8) | stuck empty (F8) |
| F1 late order | kept | kept | kept |
| Corrections reloaded later | applied | 1 of 2 ignored* | applied |
| Order committed after a newer one | kept (not a straggler) | kept (not a straggler) | dropped |

\* The correction whose old stamp equals the watermark is re-read, because the filter is `>=`; the older one is ignored.

dbt run time: about 4 s per history unthrottled, 25 to 38 s throttled (sandbox CPU).
