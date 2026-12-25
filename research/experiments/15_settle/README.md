# Experiment 15: adjustment records and the period close (Phase 10b, second half; D10, D11)

D10 says a correction to a past order is booked as a separate adjustment, dated when it was
booked, never as a rewrite of the order. D11 says each period is re-extracted once when its
settle window ends, compared with the warehouse, then closed; after close, a late change is
booked as an adjustment and flagged, never applied silently. The independent review asked for exactly
this: for revenue and margins, "historicals should not drift".

## The change (`settle/`)

Added to Experiment 11's corrected model:

1. **`adjustments`**: corrections as their own records (`raw_adjustments`), dated by
   `booked_at`. The `orders` model never reads them.
2. **`revenue_by_month`**: orders placed in the month plus adjustments booked in it.
3. **`assert_closed_periods_unchanged`**: a closed period's orders count and total must equal
   what was recorded at close (`raw_period_close`).
4. **`assert_settling_periods_match_source`**: for a period whose settle window has ended,
   the re-extract from the source must match `orders` row by row (ids and totals in cents).

The build goes from 33 to 37 nodes.

## What is proved (`research/lean/GreatBay/Settle.lean`)

- `closed_period_stable`: once a period is closed, if its orders are unchanged and new
  adjustments are booked in later periods, its revenue never changes.
- `stable_iff_orders_total`: with adjustments booked later, a closed period's revenue is
  unchanged **exactly when** its orders total is unchanged. So the closed-period check is
  exactly the check for revenue drift, not an approximation of it.
- `adjustment_lands_in_booking_period`, `restating_moves_closed_period`: the two paths on an
  example.

## Results (`run.py`)

August 2017 is the period being settled (8,776 orders, $108,687.94 at close).

| Scenario | What happens | Checks | Result |
|---|---|---|---|
| `adjustment_after_close` | August closes; a +$6.36 correction to an August order is booked on 09-02 as an adjustment | 37/37 pass on every run | August revenue stays $108,687.94; September carries the $6.36; `orders` equals a full refresh |
| `late_change_after_close` | August closes; the same correction arrives as an update to the order itself | **`assert_closed_periods_unchanged` fails** on that load | August's orders would drift to $108,694.30 |
| `missed_delete_marker` | An August order is hard-deleted at the source with no delete marker | Per-run checks: 37/37 pass. When August enters its settle window, **`assert_settling_periods_match_source` fails on exactly 1 order** | The deleted order is found at the settle point, before close |

Broken copy for CI: with the closed-period check removed, `late_change_after_close` passes
every check, so the drift would go unnoticed.

## What it settles

- **History stops drifting.** A late change after close either arrives as an adjustment and
  lands in the period it was booked, or it is flagged. Revenue for a closed period cannot
  change silently.
- **Missed delete markers have a backstop.** They are found at the settle point, which bounds
  how long a deleted order can sit in revenue (by the reviewer's rule of thumb, deletes rarely come
  after 30 days; the default window is a quarter).

## What it leaves open

- **The checks compare counts and totals,** not rows, for closed periods. That is exactly the
  revenue-drift check (`stable_iff_orders_total`), but two changes that cancel out within a
  closed month would pass it. The F21 row hash per month closes that gap; it is not wired in
  here.
- **Booking the adjustment is a person's job.** The check flags the late change; it does not
  convert it into an adjustment.
- **In this experiment raw holds the source's current state,** so the re-extract is the raw
  table. With the append-only raw layer of Phase 10a, the re-extract is a separate pull of
  the period from the source.
- Phases 10a, 10b and this experiment each run on their own copy of the Experiment 11 model.

Run from `transform/` after `dbt deps`:

```
python ../research/experiments/15_settle/run.py [scenario ...]
```
