# Experiment 10: changes to the joined tables never reach orders already loaded (Phase 8c)

`orders.sql` reads five tables: orders, order items, products, supplies and locations. Its incremental filter looks only at `ordered_at` in the orders table. So when an order item, a product price, a supply cost or a location name changes, orders already behind the watermark keep the values they were built with.

The Phase 4 proofs did not see this. They model the per-row transform as the identity, and the Lean README argued that "the same transform runs on both paths, so it cannot make them differ" (assumption 5). That argument is wrong: the transform reads other tables, and those tables change between runs. This experiment shows the defect in dbt; `research/lean/GreatBay/Joins.lean` drops the assumption and proves when the joined model is correct.

## Part 1: the defect in dbt (`run.py`)

Each scenario copies the project (`orders.sql` in the repo is unchanged), seeds, builds, then applies one or more batches, each followed by an incremental `dbt build` of models and all tests. A copy of the final database is fully refreshed as the reference, and `orders` is compared row by row on every column.

| Scenario | Filter | What happens | Rows differing | Difference (full refresh minus incremental) | Tests |
|---|---|---|---|---|---|
| `late_items` | original | An order is loaded before its items; a later order moves the watermark past it; the items arrive next run | 1 | 2 items, subtotal $16.00, order cost $4.26. The order stays with NULL items, NULL subtotal and `is_food_order` NULL | 29 of 29 pass, every run |
| `late_items_lookback` | 3-day lookback | Same | 0 | none: the lookback re-selects the order | 29 of 29 pass |
| `late_items_5d` | 3-day lookback | Same, but 5 more days of orders load before the items | 1 | Same as `late_items` | 29 of 29 pass |
| `price_change` | original | JAF-002 rises from $11.00 to $12.00 | 4,980 | Subtotal $5,483.00 (one dollar per JAF-002 item). `order_total` is unchanged | 29 of 29 pass |
| `supply_cost_change` | original | Every JAF-002 supply costs 10 cents more | 4,980 | Order cost $3,838.10 | 29 of 29 pass |
| `location_rename` | original | Brooklyn is renamed Brooklyn Heights | 20,535 | The incremental table has both names: 20,535 orders say Brooklyn, 2 say Brooklyn Heights | 29 of 29 pass |

Notes:
- The price rise shows up in `subtotal_drink_items`, not the food column, because of the swapped subtotals (F2).
- `order_total` comes from the source and does not depend on the joins, so revenue computed from it is not affected. Subtotals, item counts, food/drink flags, order cost and location names are.
- For the price, supply and rename scenarios, which table is "right" is a definition question the model never states: should an order show the price when it was placed, or today's price? A full refresh restates every order at today's price. The incremental table holds old prices for old orders and new prices for new ones, which matches neither policy, and every full refresh silently switches the table to the other one.

Run from `transform/`: `python ../research/experiments/10_joins/run.py [scenario ...]`. Evidence: `evidence/results.json`, `evidence/logs.txt`.

## Part 2: dbt vs the Lean model of the joins (`conform_joins.py`)

The Lean reference `conformJ` (`research/lean/MainJ.lean`) runs `incRunJ`, the definition the theorems in `Joins.lean` are about. Generated histories go through dbt and through `conformJ` batch by batch, and the two `orders` tables are compared on order id, `ordered_at`, `order_total`, item count, subtotal (or NULL) and location name. `order_cost` is not compared; supplies are not in the Lean model.

Histories: 12 orders at 2 stores, 4 loads. 30% of orders arrive late, 30% arrive before their items, and between loads a product price rises (probability 0.3) or a store is renamed (0.15). Plus 4 hand-written cases: late items, items for the order that holds the watermark, items inside the lookback, and a price rise with a rename. 20 random histories per filter, both filters.

**dbt vs Lean: 192 of 192 runs agree** (48 histories, 4 runs each, both filters; every dbt run succeeded).

The agreement is not only on easy runs. In 98 of the 192 runs, the incremental table differs from a full refresh of the same snapshot (43 of 48 histories have at least one), and dbt matched the Lean model's wrong table every time (`stale_count.py`, `evidence/stale_count.txt`).

The first version of the price-and-rename edge case loaded only one order before the change, so `>=` re-selected it and the case tested nothing. It was fixed (a later order now moves the watermark) and every history was re-run.

Run from `transform/` after `lake build conformJ` in `research/lean`: `python ../research/experiments/10_joins/conform_joins.py`. Evidence: `evidence/conformance.json`.
