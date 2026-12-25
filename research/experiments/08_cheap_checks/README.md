# Experiment 08: do the cheap checks work? (Phase 8a)

Phase 8 grades an AI's recommended checks against an answer key (Phase 8 plan, DECISIONS D6). Before the key can be used, every cheap check in it has to be shown to catch what it is there for, without false alarms. This experiment runs each candidate check after every incremental run, in three scenarios, and compares it with the truth: whether `orders` differs from a full refresh.

## Checks

| Check | Layer | Runs | What fails it |
|---|---|---|---|
| `monthly_totals` | L2 | every run | order count or order total (cents) by month differs between `orders` and `inlet_orders` |
| `not_empty` | L2 | every run | `orders` is empty while `inlet_orders` is not (F8) |
| `newest_matches` | L2 | every run | newest `ordered_at` differs between `orders` and `inlet_orders` |
| `source_shrinks` | L0 | every load | `raw_orders` has fewer rows than at the last load (needs the last count stored) |
| `stamps_forward` | L0 | every load | a row new or changed since the last load is stamped before the last load's newest stamp (needs the last load stored) |
| `row_level` (reference) | L2 | periodic in the plan (D11) | any row differs, in either direction; the same as comparing with a full refresh |

The three L2 checks are written as the SQL a dbt singular test runs (refs resolved to `main.*`) and are run with DuckDB directly, to keep the experiment fast. The two L0 checks need state from the previous load; the harness keeps it, as an audit table would.

## Scenarios

Same orders and seeds (2000 to 2019) as Experiments 05 to 07, plus hand-written cases.

| Scenario | Model filter | What goes wrong |
|---|---|---|
| `late_corrections` | repository (`ordered_at` watermark) | ~30% of orders arrive late, ~20% are corrected later (F1, F7); some first loads are empty (F8) |
| `deletes` | repository | as above, plus ~20% of orders hard-deleted upstream after loading (F13) |
| `straggler` | ingestion timestamp (Experiment 06) | ~15% of rows committed one load late with their old `loaded_at` (F12) |

## Results (`evidence/results.json`)

Runs where `orders` was wrong, and how many each check caught. No check raised a false alarm in any of the 139 runs where `orders` was right.

| Scenario | Histories wrong | Wrong runs | `monthly_totals` | `newest_matches` | `not_empty` | `source_shrinks` | `stamps_forward` |
|---|---|---|---|---|---|---|---|
| late_corrections | 19 of 23 | 44 | **44** (19 of 19 histories) | 12 (4) | 12 (4) | 0 | 0 |
| deletes | 22 of 23 | 56 | **54** (21 of 22) | 11 (4) | 9 (3) | 2 (2) | 0 |
| straggler | 13 of 21 | 29 | **29** (13 of 13) | 9 (3) | 9 (3) | 0 | 15 (**13 of 13**) |

- **`monthly_totals` caught 127 of 129 wrong runs.** The two it missed are `edge_delete_newest`: the deleted order and the late order it hid have the same amount and fall in the same month, so the totals still match. `newest_matches` caught both. Together the two checks caught all 129.
- **`not_empty` and `newest_matches`** fired only in the F8 histories (empty first load), except `newest_matches` on the case above. Every F8 history was also caught by `monthly_totals`.
- **`source_shrinks` is weak.** It caught 2 of 22 histories: a deletion lowers the row count only when no new order lands in the same load (`edge_delete_with_new_order` shows the miss).
- **`stamps_forward` caught every straggler history** at the load where the late row landed. It names the cause (the loader), where `monthly_totals` only says that something is wrong.

## Cost (59,199 orders, full seeds)

| | Median |
|---|---|
| `monthly_totals` | 80 ms |
| `not_empty` | 81 ms |
| `newest_matches` | 83 ms |
| `row_level` | 1,197 ms (about 15 times the cheap checks) |
| dbt incremental run of `orders` | 2.3 to 3.0 s |
| dbt full refresh of `orders` | 4.2 to 4.3 s |

DuckDB on one throttled sandbox CPU; the dbt timings include dbt's own start-up. Compare the checks with each other, not with a production warehouse. The three cheap checks cost about the same because most of their time is reading the `inlet_orders` view.

## Limits
- Histories have 12 orders. Real volumes make exact cent totals no less sensitive, but make equal-amount cancellations (the one miss) no less possible either.
- An aggregate check says which month is wrong, not which rows. Finding and repairing them still needs the row-level check or a full refresh.
- The checks read whole tables. Limiting them to recent months would be cheaper, but late orders and corrections can land in any month.

## Run

From `transform/`:

```
python ../research/experiments/08_cheap_checks/run.py
```

Settings: `EXP08_TRIALS` (default 20), `EXP08_SCENARIOS` (comma-separated subset), `EXP08_PART` (`histories`, `cost` or `both`). The script resumes from `evidence/results.json`; delete it to start over.
