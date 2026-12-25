"""Experiment 16: order items with versions and status (Phase 10c).

The independent review: individual items are refunded or returned while the order stays valid, and
items get edited. Experiment 11's corrected model already reselects an order when one of its
items is restamped, but it has no notion of status, so a refunded item is still counted and
priced. `research/lean/GreatBay/Items.lean` proves the "items" model below equals a full
refresh with items changed in place, under a weaker rule than "items are only appended":
changes arrive as restamped versions on the same order, and removals as a status, never a
hard delete.

Two models on the same raw data:
  corrected  Experiment 11's model (reads no status)
  items      the same, plus `status` on order items: only active items are counted and
             priced, while the order's stamp still covers every item

Scenarios (exp11-b is loaded on 09-01 with JAF-002 and BEV-002):
  item_refunded           JAF-002 is refunded on 09-03: status 'refunded', restamped
  item_edited             JAF-002 is changed to JAF-001 on 09-03, restamped
  item_edited_unstamped   negative control: the same edit keeps its old stamp
  item_hard_deleted       negative control: the JAF-002 row is deleted at the source

Run from transform/ (after dbt deps):
  python ../research/experiments/16_items/run.py [scenario ...]
CI: EXP16_MODELS=items runs one model; EXP16_EVIDENCE moves the output; EXP16_MUTATE=nostatus
is the broken copy (the status filter removed), which must still count the refunded item.
"""

import json, os, shutil, sys
import duckdb

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "11_corrected"))
import run as e11  # noqa: E402

OUT = os.environ.get("EXP16_EVIDENCE", os.path.join(HERE, "output"))
MODELS = os.environ.get("EXP16_MODELS", "corrected,items").split(",")
MUTATE = os.environ.get("EXP16_MUTATE", "")
e11.OUT = OUT
e11.LOG = os.path.join(OUT, "logs.txt")
L, B1, C2 = e11.L, e11.B1, e11.C2
ITEM = "'exp11-b-i1'"   # JAF-002 on exp11-b

# Batch 2 (C2) moves the watermark past exp11-b's stamp first, so only the item's own new
# stamp can reselect it (with `>=`, a change in batch 2 would be reselected anyway).
D3 = [e11.order("exp11-d", "2017-09-03 10:00:00", L(3)), e11.items("exp11-d", L(3))]
SCENARIOS = {
    "item_refunded": [B1, C2, [e11.sql(f"update raw_items set status = 'refunded', loaded_at = '{L(3)}' "
                                       f"where id = {ITEM}")] + D3],
    "item_edited": [B1, C2, [e11.sql(f"update raw_items set sku = 'JAF-001', loaded_at = '{L(3)}' "
                                     f"where id = {ITEM}")] + D3],
    "item_edited_unstamped": [B1, C2, [e11.sql(f"update raw_items set sku = 'JAF-001' where id = {ITEM}")] + D3],
    "item_hard_deleted": [B1, C2, [e11.sql(f"delete from raw_items where id = {ITEM}")] + D3],
}

# The items model: three edits to Experiment 11's orders.sql, one to inlet_order_items.
PATCHES = [
    ("        product_id,\n        loaded_at\n    from {{ ref('inlet_order_items') }}",
     "        product_id,\n        status,\n        loaded_at\n    from {{ ref('inlet_order_items') }}"),
    ("        order_items.loaded_at,\n        orders_set.ordered_at\n    from order_items",
     "        order_items.loaded_at,\n        order_items.status,\n        orders_set.ordered_at\n    from order_items"),
    ("order_items_summary as (",
     "-- Phase 10c: the order's stamp covers every item, active or not, so a refund reselects it;\n"
     "-- counts, subtotals and cost use only active items.\n"
     "item_stamps as (\n\n    select order_id, max(loaded_at) as items_loaded_at\n"
     "    from selected_items\n    group by 1\n\n),\n\n"
     "live_items as (\n\n    select * from selected_items\n    where STATUS_FILTER\n\n),\n\n"
     "order_items_summary as ("),
    ("    from selected_items\n    left join products",
     "    from live_items as selected_items\n    left join products"),
    ("    from selected_items\n    left join supplies",
     "    from live_items as selected_items\n    left join supplies"),
    ("coalesce(order_items_summary.items_loaded_at, orders_set.loaded_at)",
     "coalesce(item_stamps.items_loaded_at, orders_set.loaded_at)"),
    ("    left join order_supplies_summary\n",
     "    left join item_stamps\n        on orders_set.order_id = item_stamps.order_id\n"
     "    left join order_supplies_summary\n"),
]

_make_project_e11 = e11.make_project


def make_project(name, model):
    if model != "items":
        return _make_project_e11(name, model)
    tmp = name + "__items_tmp"
    dst = _make_project_e11(tmp, "corrected")
    final = os.path.join(OUT, name, "items", "project")
    shutil.rmtree(final, ignore_errors=True)
    os.makedirs(os.path.dirname(final), exist_ok=True)
    shutil.move(dst, final)
    shutil.rmtree(os.path.join(OUT, tmp), ignore_errors=True)
    orders = os.path.join(final, "models", "L2_bays", "orders.sql")
    for old, new in PATCHES:
        e11.replace_once(orders, old, new)
    e11.replace_once(orders, "STATUS_FILTER", "true" if MUTATE == "nostatus" else "status = 'active'")
    e11.replace_once(os.path.join(final, "models", "L1_inlets", "inlet_order_items.sql"),
                     "as loaded_at\n    from source",
                     "as loaded_at,\n        cast(status as {{ dbt.type_string() }}) as status\n    from source")
    return final


e11.make_project = make_project


def template():
    path = os.path.join(OUT, "template.duckdb")
    if os.path.exists(path):
        return path
    tmp = e11.template()
    c = duckdb.connect(tmp)
    c.execute("alter table raw_items add column status varchar default 'active'")
    c.close()
    return path


def main():
    only = sys.argv[1:] or list(SCENARIOS)
    os.makedirs(OUT, exist_ok=True)
    tmpl = template()
    path = os.path.join(OUT, "results.json")
    results = json.load(open(path)) if os.path.exists(path) else {}
    for name in only:
        results.setdefault(name, {})
        for model in MODELS:
            shutil.rmtree(os.path.join(OUT, name, model), ignore_errors=True)
            r = e11.run_one(name, model, SCENARIOS[name], tmpl)
            results[name][model] = r
            json.dump(results, open(path, "w"), indent=2, default=str)
            c = r["comparison"]
            print(name, model, "rows differing:", c["rows_differing"],
                  [b["failed"] for b in r["builds"]], "exp11-b:", c["exp11_orders"]["i"][:1],
                  "full:", c["exp11_orders"]["f"][:1], flush=True)


if __name__ == "__main__":
    sys.exit(main())
