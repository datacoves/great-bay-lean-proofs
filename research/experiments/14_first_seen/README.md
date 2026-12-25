# Experiment 14: dimension versions dated by first-seen time (Phase 10b, D10)

The independent review (`REVIEW.md`) says backdated price and name changes "happen all the time". In
Experiment 11 the corrected model's snapshots date each dimension version by the source's
`updated_at`, so one backdated price rise left **385 orders** different from a full refresh,
with all 33 checks passing.

D10 settles what "correct" means: a change takes effect from when it was entered, past
orders are never restated automatically, and any correction is a separate adjustment. This
experiment makes the model follow D10 by dating every dimension version by the loader's
`loaded_at`, the time the change was first seen, and proves the result.

## The change (`first_seen/`)

1. **Snapshots on `loaded_at`.** `snap_products`, `snap_supplies` and `snap_stores` keep the
   timestamp strategy but read `updated_at='loaded_at'`. The source's own `updated_at` is
   kept as a column and never used for dating, so a backdated value cannot reach orders
   already loaded.
2. **`stamp_log`** (incremental): every order, item, product, supply and store stamp the
   project has seen, with the run that first saw it.
3. **`assert_dims_loaded_at_forward`**: a dimension version first seen in this run must be
   stamped strictly after every order and item stamp seen in earlier runs. This is the
   loader-clock check for dimensions, like `assert_loaded_at_forward` (Experiment 13) for
   orders.

`assert_orders_not_future_dated` (Experiment 11) stays. The build goes from 33 to 35 nodes.

## What is proved (`research/lean/GreatBay/FirstSeen.lean`)

- `asOf_of_firstSeen`: if no loaded order is dated after its own load stamp, and each new
  dimension version is stamped after every stamp already loaded, the history at every
  loaded order's time is unchanged. That is Experiment 11's assumption 4, now derived from
  two run-time checks instead of assumed about the source.
- `firstSeen_always`: from an empty table, after any sequence of loads that meet those two
  checks and assumptions 1–3 and 5, the incremental table equals a full refresh. **The source
  may backdate any change.**
- `backdated_not_restated`, `backdated_applies_forward`: D10 on an example.
- `snapshot_rebuilt_restates`: the remaining risk. Rebuild the snapshot from the current
  source and history moves. The snapshot is a record, not a cache.

## Results (`run.py`)

Each scenario runs on Experiment 11's corrected model (snapshots on `updated_at`) and on the
first-seen model, with the same raw data. The final incremental table is compared, every
column, with a full refresh of a copy of the same database.

| Scenario | What happens | Experiment 11 model: rows differing from a full refresh | First-seen model | Checks (last run) |
|---|---|---|---|---|
| `backdated_change` | The JAF-002 rise from $11 to $12 is dated 2017-08-15 at the source and loaded on 09-02 | **385** ($425 subtotal), 33/33 pass | **0** | 35/35 pass |
| `price_change` (control) | The same rise dated 09-02, loaded 09-02 | 0 | 0 | 35/35 |
| `location_rename` (control) | Brooklyn becomes Brooklyn Heights | 0 | 0 | 35/35 |
| `dims_stamped_behind` (negative control) | The price row is stamped 2017-08-20, behind orders already loaded: the loader's clock went backwards | 276 ($307), 33/33 pass | 276 ($307) | **`assert_dims_loaded_at_forward` fails** on that load (34 pass, 1 fails) |
| `snapshot_rebuilt` (negative control) | After the backdated rise, the snapshots are dropped and rebuilt from the current source before the full refresh | 4,980 | 4,982 | per-run checks all pass; the full refresh fails the existing items-count test |

- **Backdating no longer moves history.** The 385 wrong orders of Experiment 11 go to 0 with
  backdating left in the source, as `firstSeen_always` predicts.
- **The negative controls fail where the proof says they must.** A dimension stamped behind
  breaks the theorem's condition; the new check reports it on the run it arrives. A rebuilt
  snapshot moves history for every JAF-002 order before the rise was seen: the rebuild keeps
  only the current version, so those orders find no price. Here an existing test happens to
  fail on the rebuilt full refresh because whole items go missing; a rebuild that re-dated
  versions by `updated_at` instead would pass every test, as `snapshot_rebuilt_restates`
  shows in Lean.

## What it settles

- **Assumption 4 is designed out.** Backdating at the source no longer moves any order already
  loaded, and a full refresh agrees. Two checks run on every load in its place.
- **D10 is now the model's behaviour, not only a rule.** The change takes effect from when we
  first saw it. In `price_change`, an order placed on 2017-09-02 at 10:00 keeps the $11 price
  ($16.00 subtotal) because the rise reached the warehouse at 23:30. Under Experiment 11 it
  got $12.

## What it leaves open

- **Never rebuild the snapshots.** No per-run check sees a rebuild; only the settle-point
  reconciliation (D11) would. Teams should protect snapshot tables like source data (backups,
  no `drop` in deploy scripts).
- **The new check does not block `orders`.** It fails the run's tests after `orders` is built.
  Making `orders` depend on `stamp_log`, as Experiment 13 does with `order_load_log`, would
  stop the build first. Left for the merge of Phases 10a and 10b into one model.
- **Adjustment records and the closed-period scenario** (D10, D11) are not built here. They
  are the second half of Phase 10b.
- Phase 10a's L1 dedup and this change are tested separately, each on top of Experiment 11's
  model. The proofs compose (`corrected_always_dedup` and `firstSeen_always` each discharge a
  different assumption of `Corrected.Load`), but no single dbt project runs both yet.

Run from `transform/` after `dbt deps`:

```
python ../research/experiments/14_first_seen/run.py [scenario ...]
```

In research CI as the job "Backdated changes, first-seen snapshots (Experiment 14)", with a
broken copy (snapshots back on `updated_at`) that must fail on `backdated_change`.
