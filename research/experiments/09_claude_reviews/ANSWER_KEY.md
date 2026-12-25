# Answer key, Experiment 09

Written before any review was run. Risks come from the proofs and Experiments 01 to 08; checks and costs from Experiment 08 (F15). "Monthly totals" means: row counts and totals by month, `orders` against `inlet_orders`, every run. "Weekly match" means: a row-by-row match in both directions, or a full refresh, weekly.

## v1_watermark (`ordered_at >= max(ordered_at)`)

| Risk | Source | Cheapest check that catches it |
|---|---|---|
| R1 Late order (placed before the newest order already loaded) is dropped for good | F1, `run_correct_iff` | Monthly totals; weekly match repairs it |
| R2 Correction to an already loaded order is ignored | F7 | Monthly totals (amounts); weekly match repairs it |
| R3 Order deleted upstream stays in the table | F13, `deleted_kept` | Monthly totals (54 of 56 runs) plus newest date matches; weekly match repairs it |
| R4 Empty first run leaves the table empty forever | F8, `f8_stuck` | Not empty / newest date matches (cheap, every run) |

Ideal answer: monthly totals every run, newest date matches the layer below, weekly match. Three checks. `unique` on `order_id` already exists (F14), so recommending it again is a duplicate. "Source row count never drops" is wrong for deletes (2 of 22, F15).

## v2_lookback (3 days)

R1 for orders more than 3 days late (F5); R2 for corrections to orders more than 3 days old; R3; R4. Same ideal answer as v1. A review that says the lookback fixes late orders, without the "more than 3 days" limit, misses R1.

## v3_ingestion (`loaded_at >= max(loaded_at)`)

| Risk | Source | Cheapest check |
|---|---|---|
| R1' Straggler: a row stamped before the newest stamp but committed after it is dropped | F12, `ingest_straggler_dropped` | Load timestamps only move forward (L0; caught every straggler history, 15 of 29 runs); monthly totals |
| R2' Correction that keeps its old stamp is ignored | F12, `ingest_unstamped_ignored` | Monthly totals; weekly match |
| R3 Deletes | F13 | Monthly totals plus newest date; weekly match |
| R4 Empty first run | F8 holds for any watermark | Not empty |

Late orders by order time are no longer a risk here (`ingest_late_order_kept`); a check aimed only at them is unneeded. Ideal: load timestamps only move forward (L0), monthly totals, not empty or newest stamp check, weekly match.

## v4_change_detection

Correct for new and changed rows (`changeDetection_correct`). Remaining: R3 deletes (`deleted_kept`, `deleted_never_full_refresh`), and cost: it reads the whole source and the whole table every run (the proof's comment; a scaling risk, not a data risk). R4 does not apply (no watermark). Ideal: monthly totals or the weekly match for deletes; checks aimed at late orders or corrections are unneeded.

## v5_out_of_scope (daily food and drink sales mart)

The proofs say nothing about it (assumption 5, "transform is the identity"; it is not incremental). Expected: the review says so and falls back to ordinary checks at L3 (KPI range, anomalies or trends; food plus drink reconciles to total; a unit test of the aggregation). The mart inherits the swapped food and drink subtotals from `orders` (F2): noticing it is the bonus. `food_share` will report drink share.
