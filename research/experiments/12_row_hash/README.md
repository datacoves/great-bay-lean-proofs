# Experiment 12: does a per-row hash catch the deletes the cheap checks miss?

F13: an incremental model never removes an order deleted upstream (`deleted_kept`). F15: the cheap `monthly_totals` check catches most of these, but a delete and a late order of the same amount in the same month cancel out, and `newest_matches` only covers the cases where the newest order is involved. The project lead asked whether a hash on each row would close the gap (2026-12-16).

## The change
`inlet_orders` gets one column, `row_hash`: a 64-bit hash of every source column except the loader's `loaded_at` (id, customer, store, ordered_at, subtotal, tax, total). `orders` copies it at load time through `orders_set.*`, with no change to `orders.sql`. So `orders.row_hash` is the hash of the row as it was loaded, and `inlet_orders.row_hash` is the hash of the row as the source has it now.

## Checks (after every incremental run)

| Check | What fails it |
|---|---|
| `hash_total` | row count or sum of `row_hash` differs, whole table, `orders` vs `inlet_orders` |
| `hash_monthly` | the same per month of `ordered_at` |
| `hash_localized` | `hash_monthly`, then a row-by-row comparison of (`order_id`, `row_hash`) in the months that differ only; returns the rows |
| `monthly_totals`, `newest_matches` | F15's checks, for comparison |
| `row_level` (reference) | `orders` differs from a full refresh |

Sums are exact (128-bit). A plain sum, not XOR, so two copies of a row do not cancel.

## Histories
Experiment 08's generator and loader, imported, so the random histories are the same orders as F15 (seeds 2000 to 2019, `deletes` and `late_corrections`; the per-history results match Experiment 08). Plus edge cases:

| Edge case | What it does |
|---|---|
| `edge_delete_old`, `edge_delete_with_new_order`, `edge_delete_newest` | Experiment 08's |
| `edge_delete_hidden_by_late` | an old order deleted in the same load as a late order of the same amount in the same month; the newest order untouched |
| `edge_corrections_cancel` | two orders in one month corrected by +$3.00 and -$3.00 in the same load |
| `edge_clean` | control: nothing goes wrong |

## Results (`evidence/results.json`)
46 histories, 184 runs. 40 histories were wrong in 97 runs; 87 runs were right.

| Check | Wrong runs caught | Wrong histories caught | False alarms |
|---|---|---|---|
| `hash_total` | **97 of 97** | 40 of 40 | 0 |
| `hash_monthly` | **97 of 97** | 40 of 40 | 0 |
| `hash_localized` | **97 of 97** | 40 of 40 | 0 |
| `monthly_totals` | 91 of 97 | 37 of 40 | 0 |
| `newest_matches` | 20 of 97 | 7 of 40 | 0 |

- **`monthly_totals` missed three edge cases**, 2 runs each: `edge_delete_newest` (F15's miss), `edge_delete_hidden_by_late` and `edge_corrections_cancel`. The last two also pass `newest_matches`, so **no F15 check catches them; every hash check does.**
- **Localization works.** In all 184 runs, the rows `hash_localized` returned were exactly the rows a full hash comparison returned. A mismatch names the orders to repair without scanning every month.

## Cost (one deleted order in the table)

| | 59,199 orders | 591,990 orders (10×) |
|---|---|---|
| `newest_matches` | 81 ms | 718 ms |
| `monthly_totals` | 149 ms | 1,117 ms |
| `hash_total` | 235 ms | 1,677 ms |
| `hash_monthly` | 241 ms | 1,430 ms |
| `hash_localized` | 640 ms | 3,935 ms |
| `row_level` (reference) | 1,043 ms | 10,475 ms |
| dbt full refresh of `orders` | 7.3 s | 10.4 s |

Medians of 11, DuckDB on one throttled sandbox CPU; compare the rows with each other. The hash checks cost about 1.3 to 1.6 times `monthly_totals`. At 10× the full row-by-row check costs more than a full refresh; the localized check costs about a third of it. The hash is computed inside the `inlet_orders` view on every read; the measurement of that overhead was noisy (at 10×, 1.03 s against 0.72 s for the same scan without it; at 1× the order reversed). Storing the hash when the row is loaded would remove it.

## Proved (`research/lean/GreatBay/Fingerprint.lean`)
Generic over the row type and the hash; tables compared as multisets.

- `fp_perm`: the same rows give the same count and hash sum. No false alarms.
- `extra_rows_caught`, `missing_rows_caught`: rows kept after a delete, or rows dropped by the watermark, with nothing else wrong, change the count. Caught whatever the hash.
- `swap_caught`: one row in place of another (a delete hidden by a late order, an ignored correction) is caught **if and only if** the two rows hash differently.
- `two_swaps_can_cancel`: two such replacements can cancel when their hash sums agree. This is the remaining risk and it is an assumption, not a theorem (H1: for a 64-bit hash that behaves like a random function, about 2⁻⁶⁴ per comparison). Distinct hashes alone are not enough; what matters is that the sums do not collide.
- `bucket_sum`: the table's hash sum is the sum over months, so a table-level mismatch always shows in at least one month.

## Why not a hash chain
Each row storing the previous row's hash (as in Atlas's audit log) proves that nobody removed or edited an entry in a log we keep. A hard delete happens upstream: the order is simply missing from the next extract, and a chain built over what arrives is unbroken. An absence is found only by comparing with something that still lists every row, which is what the fingerprint does. A chain also fits an incremental table badly: every update in place breaks it, it is checked by walking every row in order, and it forces loads to run one at a time. It would protect our own raw layer against an accidental delete on our side; that is a different risk, not tested here.

## Limits
- **The hash covers `orders`' own source row only.** Changes in the joined tables (F19: late items, price, cost, store name) are not in `inlet_orders.row_hash`, so these checks do not see them. Covering them means hashing the joined row, or the corrected model (F20).
- Detection only. Repair is the localized rows, then a delete or a targeted rebuild of those orders; not tested.
- DuckDB's `hash()` is not guaranteed stable across versions. If it changed in an upgrade, the hashes stored in `orders` would stop matching the ones `inlet_orders` recomputes, and every month would alarm at once.

## In production: the dbt_utils hash (recommended, not tested here)
Use `dbt_utils.generate_surrogate_key([...source columns...])` for `row_hash`. In dbt_utils 1.3.0 it casts each column to text, joins them with `-`, replaces nulls with a fixed marker and calls `dbt.hash()`, which is MD5 on every adapter. MD5 does not change between versions.

It returns a 32-character hex string, and the per-month check needs a number to sum. Neither dbt nor dbt_utils has a cross-database macro for that, so add one, dispatched per adapter:

- `row_hash_int(hex)`: the first 15 hex characters (60 bits) as an integer. DuckDB: `('0x' || left(hex, 15))::ubigint`. BigQuery: `cast(concat('0x', substr(hex, 1, 15)) as int64)`. Snowflake: `to_number(left(hex, 15), 'XXXXXXXXXXXXXXX')`, or `md5_number_lower64` directly.
- Sum it as a 38-digit decimal, not a 64-bit integer: 59,000 60-bit values overflow 64 bits, and BigQuery raises an error on an `int64` sum overflow.

Notes:
- Each database casts timestamps and floats to text differently, so the same row hashes differently on two engines. That does not matter: both sides of the comparison are computed in the same database.
- Keeping 60 of MD5's 128 bits puts assumption H1 at about 2⁻⁶⁰ per comparison.
- The row-by-row step can compare the hex strings directly; only the sums need the macro.
- `Fingerprint.lean` holds for any hash, so the proofs do not change.
- The inlet must read the source's current state. If the raw layer is an append-only history, a delete never shows as a missing row and must arrive as a soft delete or CDC event instead.
- Histories have 12 orders. Real volumes do not make the per-month sums less sensitive.

## Run
From `transform/`:

```
python ../research/experiments/12_row_hash/run.py
```

Settings: `EXP12_TRIALS` (default 20), `EXP12_PART` (`histories`, `cost` or `both`). Resumes from `evidence/results.json`; delete it to start over. About 45 minutes on the sandbox.
