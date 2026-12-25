# Lean proofs: incremental `orders` vs full refresh (Phase 4)

A Lean 4 model of `transform/models/L2_bays/orders.sql` and proofs about when an incremental run gives the same table as a full refresh. `orders.sql` is not changed.

## Check it

```
cd research/lean
lake build          # fetches Batteries v4.15.0 from GitHub, builds 15 of its modules, checks the proofs
lake env lean Axioms.lean
```

Toolchain: Lean 4.15.0 (`lean-toolchain`). Dependency: Batteries v4.15.0 only, pinned in `lake-manifest.json`. Mathlib is not used; its prebuilt cache was not reachable from the sandbox, and the proofs did not need it.

## Conformance reference (`Main.lean`)

`lake build conform` builds `.lake/build/bin/conform`. It runs `incRun`, the same definition the theorems use, over a sequence of source snapshots. Experiment 05 compares its output with dbt (F10).

## What is proved (`GreatBay/Incremental.lean`)

| Theorem | Statement |
|---|---|
| `run_correct_iff` | For **any** row filter: one incremental run gives exactly the full-refresh table **if and only if** every new or changed source row passes the filter ("the batch condition") |
| `revenue_correct` | Under the batch condition, revenue on the incremental table equals revenue on a full refresh |
| `changeDetection_correct` | Comparing every source row with the target always meets the batch condition, so it is always correct. It reads both tables in full on every run |
| `f8_stuck` | On an empty target the watermark filter selects nothing, for **every** lookback and **every** source: the table stays empty forever (F8) |
| `f1_dropped`, `f1_revenue_short` | Example: a late order is dropped; revenue is 2,226 cents short (F1) |
| `f7_ignored`, `f7_revenue_short` | Example: a correction to a loaded order is ignored; revenue is 1,272 cents short (F7) |
| `f5_lookback` | Example: a 3-day lookback keeps a 2-day-late order and drops an 11-day-late one (F5) |

### Ingestion timestamps (`GreatBay/Ingest.lean`, Phase 7)

The same model with the timestamp read as `loaded_at` and lookback 0 (the filter `loaded_at >= max(loaded_at)`). No new assumptions.

| Theorem | Statement |
|---|---|
| `ingest_correct_iff` | On a non-empty target with newest stamp `w`: one run equals a full refresh **if and only if** every new or changed source row is stamped at or after `w` |
| `ingest_revenue_correct` | If the loader stamps monotonically in that sense, revenue matches a full refresh |
| `ingest_late_order_kept` | Example: an order placed long ago but loaded after the watermark is kept (F1 fixed) |
| `ingest_straggler_dropped` | Example: a row stamped before the watermark but committed after it is dropped; 2,226 cents short |
| `ingest_unstamped_ignored` | Example: a correction that keeps its old stamp is ignored; 1,272 cents short |
| `ingest_restamped_kept` | Example: the same correction, restamped, is applied |

Experiment 06 tests these against dbt (F12).

### Breaking assumptions 1 and 2 (`GreatBay/Assumptions.lean`, Phase 7)

| Theorem | Statement |
|---|---|
| `deleted_kept` | For **any** filter: an order in the target that is no longer in the source stays in the target after the run |
| `deleted_never_full_refresh` | So the table can never equal a full refresh while it holds a deleted order, whatever the filter (including change detection) |
| `deleted_revenue_over` | Example: an old order purged upstream is still counted; revenue 636 cents too high |
| `deleted_holds_watermark` | Example: the newest order purged keeps holding the watermark, so a late order older than it is dropped |
| `dup_same_load` | Example: an order delivered twice in one load; incremental equals full refresh, and both count it twice |
| `dup_later` | Example: an old order delivered again later; incremental keeps 1 copy, a full refresh 2 |

Experiment 07 tests these against dbt (F13, F14).

### The joins (`GreatBay/Joins.lean`, Phase 8c)

Drops assumption 5 for the joins. Orders, order items, product prices and location names are modelled; the output row carries the item count, the subtotal (`none` when the order has no items) and the location name. dbt filters the orders and then joins only the selected ones; `incRunJ` does the same.

| Theorem | Statement |
|---|---|
| `run_correct_iffG` | `run_correct_iff` for any row type and key. `runWith_is_generic` checks the Phase 4 theorem is the special case |
| `build_filter` | Filtering orders on `ordered_at` before the join gives the same rows as filtering the joined rows after it |
| `joined_run_correct_iff` | One incremental run of the joined model gives exactly the full-refresh table **if and only if** every order whose **joined** row is new or changed passes the `ordered_at` filter. Items, prices and names change the joined row without moving `ordered_at` |
| `joined_stale` | So if an order behind the watermark (minus the lookback) has a changed joined row, the run is wrong, whatever else happens |
| `changeDetectionG_correct` | Comparing every joined row with the target is always correct. For the joins it means rebuilding every order's joined row on every run |
| `late_items_missed` | Example: an order loaded without items keeps 0 items and a NULL subtotal; a full refresh has 2 items and 1600 cents (F19) |
| `late_items_lookback_caught` | Example: a lookback that reaches the order picks the items up |
| `price_change_mixed` | Example: after a price rise, the old order keeps 1600 and the new ones show 1700; a full refresh shows 1700 for all |
| `rename_mixed` | Example: after a rename, the table holds both names for one location |

`conformJ` (`MainJ.lean`) runs `incRunJ` for Experiment 10's conformance check.

### The corrected model (`GreatBay/Corrected.lean`, Phase 9)

A corrected `orders` (Experiment 11, `research/experiments/11_corrected/corrected/orders.sql`), proved right. Three changes: prices, costs and names are joined **as of `ordered_at`** from snapshots (decision D9); orders and items carry `loaded_at`, and a run reprocesses every order whose own stamp **or any of its items' stamps** is at or after the target's newest stamp; an **empty target** selects every order. Dimensions are a history `h : Nat → Dims`; a row's stamp is the newest of its order's and items' stamps.

| Theorem | Statement |
|---|---|
| `corrected_step` | If the target equals a full refresh of the previous load and the load meets the assumptions below (`Load`), one run equals a full refresh of the new load |
| `first_run` | On an empty target a run **is** a full refresh (the fix for F8) |
| `corrected_always` | From an empty table, after **any sequence of loads** that each meet the assumptions, the table equals a full refresh of the latest load. This states repeated runs as a theorem (assumption 7 below, for this model) |
| `incRun_nodup`, `runAll_correct` | The steps of that induction: a run keeps one row per order, and correctness carries from run to run |
| `build_filter`, `incRun_eq` | Selecting orders by their own or their items' stamps equals filtering the joined rows on the row's stamp, so `run_correct_iffG` applies |
| `late_items_fixed` | Example: items arriving after the watermark passed their order are picked up; an older order is not reprocessed |
| `change_as_of` | Example: after a price rise and a rename, old orders keep the old price and name and new orders get the new ones, on both paths (D9) |
| `backdated_breaks` | Example: a price change dated before an already-loaded order breaks assumption 4, and the run differs from a full refresh |

The assumptions (`Load`), each with what checks it:

| # | Assumption | Checked by |
|---|---|---|
| 1 | Load stamps move forward: a new or changed order, and a new item, is stamped at or after every stamp already loaded | `assert_loaded_at_forward` on every run, which stops `orders` (Experiment 13; replaces F15's `stamps_forward`); a loader whose corrections keep their old stamp breaks it (F12) |
| 2 | Order items are only appended, never changed or removed in place | Not checked by a test; the periodic row-level reconciliation catches the effect |
| 3 | Orders are never deleted | Row-hash fingerprint per month, every run (F21, `Fingerprint.lean`); the periodic target-to-source check for repair (F13) |
| 4 | The dimension history is never rewritten for a time an already-loaded order was placed at: changes are not backdated, and no order is dated in the future | `assert_orders_not_future_dated` (Experiment 11) for future-dated orders; backdated changes only by the periodic reconciliation |
| 5 | One row per order in the source and the target | **Designed out for orders in Phase 10a**: the L1 dedup (`Dedup.lean`, `corrected_always_dedup`); conflicting versions with the same stamp fail `assert_raw_orders_no_conflicting_versions`. Items: still the `unique` tests until Phase 10c |

`conformC` (`MainC.lean`) runs `Corrected.incRun` and a full refresh after every load for Experiment 11's conformance check.

### Duplicates removed at L1 (`GreatBay/Dedup.lean`, Phase 10a)

The L1 inlet keeps each order's latest load (`qualify row_number() over (partition by order_id order by loaded_at desc) = 1`, Experiment 13). `latest_nodup`: one row per order, whatever was loaded. `latest_iff`: with no two different rows of one order sharing a `loaded_at` (`NoConflict`, checked by `assert_raw_orders_no_conflicting_versions`), a row is kept exactly when no row of its order was loaded later. `mem_ids_latest`: no order lost or invented. `corrected_always_dedup`: `corrected_always` with assumption 5 discharged for orders, so the corrected model needs assumptions 1 to 4 only. Order items are not deduplicated yet (Phase 10c).

### Dimension versions dated by first-seen time (`GreatBay/FirstSeen.lean`, Phase 10b)

The snapshot is modelled as a log of versions, each dated by the load that first brought it
in (`Ver.la`), and `hist` reads the newest version at or before a time. `asOf_of_firstSeen`
derives `Corrected.Load.asOf` (assumption 4) from two run-time checks: no loaded order is
dated after its load stamp, and new versions are stamped after every stamp already loaded.
`firstSeen_always` is `corrected_always` with assumption 4 replaced by those checks, so the
source may backdate freely. `snapshot_rebuilt_restates` shows the one remaining way history
moves: rebuilding the snapshot from the current source. See F23 and Experiment 14.

### Adjustments and closed periods (`GreatBay/Settle.lean`, Phase 10b)

Revenue for a period is orders placed in it plus adjustments booked in it.
`closed_period_stable`: a closed period's revenue never changes while its orders are unchanged
and adjustments are booked later. `stable_iff_orders_total`: under the same condition, revenue
is unchanged exactly when the orders total is, so the dbt closed-period check is the drift
check. See F24 and Experiment 15.

### Item versions and status (`GreatBay/Items.lean`, Phase 10c)

Items carry an id and an `active` flag. The order counts and prices active items only, and its
stamp covers all of them. `items_step` and `items_always` prove the model equals a full refresh
when items change in place by restamped versions on the same order and are removed by status
instead of being deleted, which replaces "items are only appended". See F25 and Experiment 16.

### Row-hash fingerprints (`GreatBay/Fingerprint.lean`, Phase 9b)

What comparing row counts and hash sums (Experiment 12) guarantees, for any row type and hash. `fp_perm`: the same rows give the same fingerprint, so no false alarms. `extra_rows_caught`, `missing_rows_caught`: kept deletes or dropped orders change the count, whatever the hash. `swap_caught`: one row in place of another is caught if and only if the two hash differently. `two_swaps_can_cancel`: two replacements can cancel when their hash sums agree; that remaining risk is assumption H1, not proved away. `bucket_sum`: a table-level difference shows in at least one month.

`run_correct_iff` is the general result. F1, F5 and F7 are instances of the batch condition failing; the examples show each one concretely (checked by evaluation with `decide`). F8 is proved in general.

Axioms (`Axioms.lean`): the three general theorems and `f8_stuck` use `propext`, `Classical.choice` and `Quot.sound`; the examples use `propext` and `Quot.sound`. These are Lean's standard axioms. No `sorry`, `admit` or `axiom` declarations.

## Time columns

The independent review asks to keep these distinct. The proofs use them as follows:

| Column | Meaning | Who sets it | Used for |
|---|---|---|---|
| `ordered_at` (the source's `created_at`) | When the business event happened | The source system | The as-of join (D9, D10); reporting by date. Never for selecting rows: it can arrive late (F1) |
| `updated_at` | When the source says the record changed | The source system, possibly typed in after the fact | Not trusted for ordering: it can be backdated (the reviewer, answer 4). Phase 10b dates snapshots by first-seen time instead (D10) |
| `loaded_at` | When the loader wrote the row into the raw layer | The loader | The only stamp selection and dedup rely on. Must move forward (assumption 1), checked by `assert_loaded_at_forward` |
| `first_seen_at` | When a dbt run first saw a row | dbt (`order_load_log`) | The forward check; in Phase 10b, the effective date of a dimension change |

## Assumptions and abstractions

These are where the model could differ from dbt. They are the part a reviewer should check.

1. **One row per order** in the source snapshot and in the target. A correction replaces a row; it does not add one. The repository's `unique` tests check this at run time (F14).
2. **No deletions.** Every order in the target is still in the source. Hard deletes break correctness for every filter (F13, `deleted_kept`), and no existing test checks this assumption.
3. **Run semantics.** A run is delete+insert on `unique_key`, as dbt-duckdb executes it for this model (seen in the Experiment 03 dbt log).
4. **NULL watermark.** `max(ordered_at)` of an empty table is NULL, and `ordered_at >= NULL` is not true, so nothing is selected. This matches dbt on DuckDB (F8, Experiment 04).
5. **Transform is the identity** (`Incremental.lean`, `Ingest.lean`, `Assumptions.lean`). Joins, cents to dollars and subtotals are not modelled. The original text here said "the same transform runs on both paths, so it cannot make them differ". **That was wrong** for `orders.sql`: the transform reads order items, products, supplies and locations, which change between runs, and the incremental path keeps rows built from their old contents (F19, Experiment 10). `Joins.lean` drops this assumption for items, prices and names. Supplies are not modelled but join the same way. This assumption also means these proofs say nothing about whether the transform is right: **F2 (swapped subtotals) is out of scope** and needs its own specification.
6. **Time and money are natural numbers** (timestamps as integers, amounts in cents). The dbt model stores `order_total` as FLOAT; floating-point rounding is not modelled.
7. **One run at a time.** The theorems are about a single run from any target state. Repeated runs follow by applying them run after run. For the corrected model this is now a theorem (`corrected_always`); for the original model it is not stated separately.

The link between this model and the real dbt model is not proved. Phase 5 (Experiment 05, F10) tests it: 424 of 424 dbt runs on DuckDB matched the model.

## Cost (this sandbox)

- 350 lines of Lean, 26 theorems (7 general, 1 general F8, the rest examples). `Incremental.lean` is 221 lines and 14 theorems. Phase 7 added `Ingest.lean` (63 lines, 6 theorems) and `Assumptions.lean` (66 lines, 6 theorems), each written in one session.
- Phase 8c added `Joins.lean` (about 280 lines, 13 theorems, about 1.6 s to check) and `MainJ.lean` (the `conformJ` reference), written in one session.
- Phase 9 added `Corrected.lean` (about 380 lines, 17 theorems and lemmas, about 2.3 s to check) and `MainC.lean` (the `conformC` reference), written in one session. Four errors on the first check: one proof step, one `first_run` simplification, and two examples that loaded every order with the same stamp, so the `>=` filter re-selected everything and the examples tested nothing. They were rewritten with a third load.
- Checking the file: about 1.1 s. First build including Batteries: under a minute.
- Effort: written and checked in one session.
