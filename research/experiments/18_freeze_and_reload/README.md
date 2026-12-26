# Experiment 18: freeze old orders and reload the last 60 days

A full refresh rebuilds `orders` from the beginning. The cheaper option is to freeze orders older than a cutoff, then delete and reload everything newer on a schedule. This experiment checks what a 60-day reload picks up, what it misses, and what it does to prices.

## The models

Both delete every order placed in the last 60 days (a `pre_hook`), then load that window again from the source. The cutoff is 60 days before the newest order in the source, so it falls in early July 2017.

- **`today_price`:** the project's own `orders`, which joins to the current product price.
- **`snapshots`:** Experiment 14's model, which joins each order to the price in effect when it was placed, with versions dated by load time.

`run.py` makes both by patching copies of those models. The project's own `orders.sql` isn't changed.

## Part 1: what the reload catches

Each scenario changes one thing in the source and runs one reload with all tests. The result is compared with a full refresh of the same data.

| What changed | `today_price`: orders that differ | `snapshots`: orders that differ | Tests |
|---|---|---|---|
| A late order dated inside the window | 0 | 0 | all pass |
| A correction to an order inside the window | 0 | 0 | all pass |
| An order inside the window is deleted at the source | 0 | 0 | all pass |
| One product goes from $11 to $12 | 3,693 | 0 | all pass |
| A late order dated in May, before the window | 1 | 1 | monthly totals fail |
| A correction to an order from May | 1 | 1 | monthly totals fail |
| An order from May is deleted at the source | 1 | 1 | monthly totals fail |

- **Inside the window, the reload matches a full refresh,** deletes included. It works because the window is deleted first. A merge would leave a deleted order in the table.
- **Older changes are missed,** and `assert_orders_monthly_totals_match` reports each one. It compares order counts and `order_total` by month with the layer below.
- **Prices need history.** With today's price, the reload moved the subtotal of 1,287 orders already in the table, by $1,425. The orders behind the window kept the old price, so the table no longer matched a full refresh either. All tests passed. With snapshots, the reload changed no past subtotal.

## Part 2: load stamps that go backwards

`tests/assert_load_stamps_move_forward.sql` fails when an order is missing from `orders` and is stamped earlier than rows already there. It runs on Experiment 11's corrected model, which filters on load time.

| What arrives | In the table afterwards? | Tests |
|---|---|---|
| A late order with a correct load stamp | Yes | all pass |
| The same order, stamped behind rows already loaded | No | only `assert_load_stamps_move_forward` fails |

It covers missing orders only. A correction stamped too early isn't reported, because its order is already in the table. Experiment 13's `assert_loaded_at_forward` is the fuller check.

## Limits

- One demo project with synthetic data, on DuckDB. One hand-written case per scenario.
- There's no Lean proof for the reload.
- Sixty days is an example. The right window depends on how late changes arrive in your source (`research/REVIEW.md` has one practitioner's rules of thumb).
- When a test fails, dbt skips the four checks and models downstream of it. That's the `SKIP=4` in the evidence.

Run from `transform/` after `dbt deps`: `python ../research/experiments/18_freeze_and_reload/run.py`. Evidence: `evidence/results.json`.
