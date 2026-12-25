# Experiment 04: what conventional checks catch, and what they cost

Phase 3 compares the checks a dbt team would reach for before formal methods. Experiments 02 and 03 covered a lookback window and reconciliation tests. This experiment covers three more: dbt unit tests, a randomised property test, and a full-refresh comparison. It also records a defect the property test found that nobody had written a test for (F8). Results are summarised in `research/FINDINGS.md` (F8 and the check table).

## Run
From the repo root, with Python 3.12:

```bash
python -m venv .venv && . .venv/bin/activate
pip install -r requirements.txt
cd transform
export DBT_PROFILES_DIR=.
dbt deps
python ../research/experiments/04_conventional_checks/run.py              # all parts
python ../research/experiments/04_conventional_checks/run.py property     # one part
```

Parts: `unit`, `diff`, `property`, `empty_start`. Each runs on copies of the dbt project under `output/`; the repo's `orders.sql` is never modified. `EXP04_TRIALS` sets the number of property trials per scenario (default 10). Committed copies of `output/results.json` and `output/logs.txt` are in `evidence/`.

## Parts

### unit: dbt unit tests (dbt 1.8+)
Three tests in `_orders_unit_tests.yml` (written into the project copy), one per defect:

| Test | Input | Expects |
|---|---|---|
| `ut_late_order_is_loaded` | existing table has an order at the watermark; source adds one order 11 days earlier and one later | all three orders in the model's output |
| `ut_correction_is_applied` | existing table has an order 31 days back at 4.24; source re-states it at 10.60 | that order at 10.60 in the output |
| `ut_food_and_drink_subtotals` | one food item at 5.00 and one drink at 3.00 | food subtotal 5.00, drink 3.00 |

Run against the original model, the 3-day lookback, and a sanity variant with no incremental filter and the subtotals un-swapped. The sanity variant must pass all three; that shows the tests check what they claim.

### diff: full-refresh comparison
On the full seed data: baseline build, then one batch with an on-time order, a 2-day late order, an 11-day late order and a correction to an order 31 days back. The incremental run and a full refresh run on two copies of the database; a query compares `order_id`, `order_total` and `subtotal_food_items` in both directions. Records wall-clock time of each and the number of source orders each one reads.

### property: randomised property test
Property: after any sequence of batches, the incremental table equals a full refresh of the same source.

Each trial (fixed seed 1000 + n) starts from the seeds with `raw_orders` and `raw_items` emptied, generates 12 orders in September 2017, and delivers them in 4 batches (cutoffs on days 8, 16, 24 and 31):
- each order is late with probability 0.25, by 1 to 15 days;
- each order is corrected later (subtotal +5.00) with probability 0.15, 1 to 20 days after it arrives;
- anything arriving after day 31 is never delivered, to source or reference alike.

After each batch, `dbt run --select orders`. After the last, a full refresh on a copy, then the same comparison as `diff`. 10 trials per scenario, original and 3-day lookback. No shrinking: a failing trial is reported as generated. dbt runs in-process here (`dbtRunner`) to cut start-up time; the other parts use the CLI.

### empty_start: reproduction of F8
Found by property trial seed 1001, whose first batch happened to be empty. Reproduced on the full seeds: first incremental run with an empty source, then all 59,199 orders arrive, then `dbt build --select orders`.

## Recorded result (2026-12-12)

**Unit tests.** Original and lookback: all 3 fail, each for the intended reason (dbt's diff shows the late order missing, the corrected order missing, and food and drink swapped). Sanity variant: all 3 pass.

**Full-refresh comparison.** Finds the 2-day and 11-day late orders and the correction (3 orders). Does not find the swapped subtotals, because both sides compute them the same wrong way.

| Step | Source orders read | Wall clock |
|---|---|---|
| Incremental run | 2 | 5.1 s |
| Full refresh | 59,202 | 8.4 s |
| Comparison query | 118,404 (both tables) | 0.03 s |

Wall-clock times are dominated by dbt start-up at this size and are not a cost model; the rows read are the scale-independent figure.

**Property test.** The property fails in 9 of 10 trials for the original model and 7 of 10 for the lookback. Every failure is explained by a late order or correction older than the filter boundary, or by F8 (seed 1001, both scenarios). It never flags F2. About 8 minutes per 10 trials in this sandbox.

**Empty start (F8).** Both scenarios: 0 rows after the first run, still 0 rows after 59,199 orders arrive. Five of the six tests selected on `orders` pass on the empty table. The sixth errors only because this reproduction did not build `inlet_customers`; that is a setup artefact, not a test catching the defect.

## Limits
- Property trials are small (12 orders) and few (10 per scenario). They show the property is easy to break, not how often it breaks in production.
- Lateness in the generator is measured from the order's own time, not from the watermark at arrival, so "late" orders sometimes still load.
- The sandbox CPU was throttled during this run; timings vary between runs.
