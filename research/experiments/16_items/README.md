# Experiment 16: order items with versions and status (Phase 10c)

The independent review (`REVIEW.md`, assumption 2): individual items are refunded or returned while the
order stays valid, and items get edited. Experiment 11's corrected model assumes items are only
ever appended. In practice it already reselects an order when one of its items is restamped,
but it reads no status, so **a refunded item stays in the order's count, subtotal and cost**,
and the table still equals a full refresh. Both are wrong the same way, so no comparison and
no test notices.

## The change (the "items" model)

Four edits to Experiment 11's `orders.sql`, one to `inlet_order_items` (applied by `run.py`):

1. Order items carry a `status` (`active`, `refunded`, `returned`, ...).
2. Counts, subtotals and cost use only **active** items.
3. The order's load stamp still covers **every** item, active or not, so a refund reselects
   the order.

## What is proved (`research/lean/GreatBay/Items.lean`)

"Items are only appended" is replaced by a weaker rule:

- an item is changed in place (refunded, returned, edited) by a new version **on the same
  order, restamped** at or after every stamp already loaded;
- an item is **never hard-deleted**: a removal arrives as a status, like a delete marker;
- new items are stamped forward, as before.

`items_step` and `items_always`: under that rule, from an empty table, after any sequence of
loads, the incremental table equals a full refresh. `refund_drops_item` and
`edit_unstamped_missed` check a refund and the negative case on examples.

## Results (`run.py`)

exp11-b is loaded on 2017-09-01 with JAF-002 ($11) and BEV-002 ($5).

Each scenario first loads exp11-b (batch 1), then another order that moves the watermark past
exp11-b's stamp (batch 2), so in batch 3 only the item's own new stamp can reselect it.

| Scenario | What happens | Expected (proof) |
|---|---|---|
| `item_refunded` | JAF-002 on exp11-b is refunded on 09-03: status `refunded`, restamped | Equals a full refresh; exp11-b counts 1 item, $5.00 subtotal |
| `item_edited` | JAF-002 is changed to JAF-001 on 09-03, restamped | Equals a full refresh; the order's cost follows the new product |
| `item_edited_unstamped` (negative control) | The same edit keeps its old stamp | Differs from a full refresh (`edit_unstamped_missed`) |
| `item_hard_deleted` (negative control) | The JAF-002 row is deleted at the source | Differs from a full refresh: a removal must be a status |

**Measured so far (this sandbox).** On `item_refunded`, Experiment 11's model equals a full
refresh, every check passes, and exp11-b still shows **2 items, $16.00 subtotal, $4.26 cost**:
the refunded item is counted on both sides. In an earlier two-batch version of the same
scenario, the items model equaled a full refresh with exp11-b at **1 item, $5.00 subtotal,
$1.75 cost**. The full four-scenario run of the items model did not finish here: the sandbox
was CPU-starved (about 95% steal time) and each dbt build took around five minutes. Research
CI runs all four scenarios and the broken copy on every pull request ("Item refunds and edits
(Experiment 16)"); its `results.json` is kept as a workflow artifact.

**Measured in research CI** (PR #25, run 50500031213, 2026-12-19; every later research PR has
rerun it green). exp11-b after batch 3, as items, subtotal, cost:

| Scenario | Incremental | Full refresh | Rows differing | As predicted |
|---|---|---|---|---|
| `item_refunded` | 1, $5.00, $1.75 | 1, $5.00, $1.75 | 0 | Yes: equal, refunded item dropped |
| `item_edited` | 2, $16.00, $2.96 | 2, $16.00, $2.96 | 0 | Yes: equal, cost follows the new product |
| `item_edited_unstamped` (control) | 2, $16.00, $4.26 | 2, $16.00, $2.96 | 1 | Yes: the edit is missed, cost stays at the old product's |
| `item_hard_deleted` (control) | 2, $16.00, $4.26 | 1, $5.00, $1.75 | 1 | Yes: the deleted item is still counted |
| Broken copy, no status filter, `item_refunded` | 2, $16.00, $4.26 | 2, $16.00, $4.26 | 0 | Yes: the refunded item is counted on both sides, so no comparison catches it |

All four scenarios behave as `Items.lean` predicts, and the broken copy fails as it must. The
broken copy is the point of the experiment: without the status filter, incremental and full
refresh agree on the wrong number.

The first version of the negative controls changed the item in batch 2, where the `>=` filter
reselected exp11-b anyway, so the unstamped edit looked harmless. Moving the watermark first
(batch 2) fixed that, the same trap as `future_dated` in Experiment 11.

## What it settles

- **Assumption 2 is designed out** for refunds, returns and edits. They change the order the
  next run, and a full refresh agrees.
- **What remains is a rule for the loader, not the business:** a changed item must be
  restamped, and a removed item must arrive as a status. Both are the same rules as for orders
  (assumption 1 and delete markers). Breaking either leaves the order stale, and no per-run
  check sees it; the settle-point re-extract (D11, Experiment 15) is the backstop.

## What it leaves open

- The settle check in Experiment 15 compares orders, not items. An item-level re-extract at the
  settle point would catch unstamped edits and hard-deleted items directly.
- Duplicated item rows (the item counterpart of Phase 10a's dedup) are not handled here.
- Phases 10a, 10b and 10c each run on their own copy of the Experiment 11 model. The proofs
  each discharge a different assumption of the same model; no single dbt project runs them all.

Run from `transform/` after `dbt deps`:

```
python ../research/experiments/16_items/run.py [scenario ...]
```
