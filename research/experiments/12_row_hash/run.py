"""Experiment 12: does a per-row hash catch hard deletes the cheap checks miss?

F13: an incremental model never removes a row deleted upstream. F15: the cheap
`monthly_totals` check catches most of these, but a delete and a late order of the
same amount in the same month cancel out. This experiment adds a hash of each
source row in the inlet (`inlet_orders.row_hash`, computed from every source column
except the loader's `loaded_at`). `orders` copies it at load time (`orders_set.*`),
so `orders.row_hash` is the hash of the row as it was loaded, and
`inlet_orders.row_hash` is the hash of the row as it is now.

Checks, run after every incremental run:

  hash_total       row count and sum of row_hash, whole table, orders vs inlet_orders
  hash_monthly     the same, per month of ordered_at
  hash_localized   hash_monthly, then a row-by-row comparison of (order_id, row_hash)
                   in the months that differ only; reports the rows it finds
  monthly_totals   F15: count and order_total cents per month (for comparison)
  newest_matches   F15: max(ordered_at) matches (for comparison)
  row_level        reference: orders differs from a full refresh (Experiment 08)

Sums are exact: DuckDB's hash() is a 64-bit unsigned integer and sum() of it is a
128-bit integer, so nothing wraps. A plain sum, not XOR, so duplicates do not cancel.

The histories, seeds and loader are Experiment 08's (imported), so the numbers line
up with F15, plus edge cases built to defeat monthly_totals and newest_matches.

Run from transform/:  python ../research/experiments/12_row_hash/run.py
Settings: EXP12_TRIALS (default 20), EXP12_PART (histories, cost or both).
"""

import importlib.util, json, os, shutil, statistics, sys, time
from collections import Counter
import duckdb

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "output")
EVID = os.path.join(HERE, "evidence")
TRIALS = int(os.environ.get("EXP12_TRIALS", "20"))
PART = os.environ.get("EXP12_PART", "both")

spec = importlib.util.spec_from_file_location(
    "exp08", os.path.join(HERE, "..", "08_cheap_checks", "run.py"))
e8 = importlib.util.module_from_spec(spec)
spec.loader.exec_module(e8)
e8.OUT, e8.LOG = OUT, os.path.join(OUT, "logs.txt")

LOADED_AT = "cast(loaded_at as {{ dbt.type_timestamp() }}) as loaded_at"
ROW_HASH = ("hash(cast(id as varchar), cast(customer as varchar), cast(store_id as varchar), "
            "cast(ordered_at as timestamp), cast(subtotal as bigint), cast(tax_paid as bigint), "
            "cast(order_total as bigint)) as row_hash")

HASH_SQL = {
    "hash_total": """
        select 1 where (select count(*) from main.inlet_orders) <> (select count(*) from main.orders)
           or (select coalesce(sum(row_hash::hugeint), 0) from main.inlet_orders)
              <> (select coalesce(sum(row_hash::hugeint), 0) from main.orders)""",
    "hash_monthly": """
        with s as (select date_trunc('month', ordered_at) m, count(*) n, sum(row_hash::hugeint) h
                   from main.inlet_orders group by 1),
             t as (select date_trunc('month', ordered_at) m, count(*) n, sum(row_hash::hugeint) h
                   from main.orders group by 1)
        select coalesce(s.m, t.m) from s full outer join t on s.m = t.m
        where s.n is distinct from t.n or s.h is distinct from t.h""",
}
LOCALIZE_SQL = """
    with bad as ({monthly}),
         s as (select order_id, row_hash from main.inlet_orders
               where date_trunc('month', ordered_at) in (select * from bad)),
         t as (select order_id, row_hash from main.orders
               where date_trunc('month', ordered_at) in (select * from bad))
    (select * from s except all select * from t)
    union all
    (select * from t except all select * from s)"""
LOCALIZE_SQL = LOCALIZE_SQL.format(monthly=HASH_SQL["hash_monthly"])
# Row-level on the hash alone (to check localization finds what the full scan finds).
ROW_HASH_FULL_SQL = """
    (select order_id, row_hash from main.inlet_orders except all select order_id, row_hash from main.orders)
    union all
    (select order_id, row_hash from main.orders except all select order_id, row_hash from main.inlet_orders)"""
CHEAP = {**HASH_SQL, "monthly_totals": e8.CHECKS_SQL["monthly_totals"],
         "newest_matches": e8.CHECKS_SQL["newest_matches"]}
CHECKS = ["hash_total", "hash_monthly", "hash_localized", "monthly_totals", "newest_matches"]


def make_project(name):
    dst = e8.make_project(name, ingest=False)  # adds loaded_at to inlet_orders
    e8.replace_once(os.path.join(dst, "models", "L1_inlets", "inlet_orders.sql"),
                    LOADED_AT, LOADED_AT + ",\n        " + ROW_HASH)
    return dst


def edge_cases(products):
    sku, price = products[0]
    o = e8.order
    a = o("a", "2017-09-02 12:00:00", 2.5, price, sku)
    b = o("b", "2017-09-10 12:00:00", 10.5, price, sku)
    big = price + 1000
    return {
        # From Experiment 08 (F15).
        "edge_delete_old": ([a, b], [], [{"id": "a", "arrival": 17}]),
        "edge_delete_with_new_order": ([a, b, o("c", "2017-09-18 12:00:00", 18.5, price, sku)], [],
                                       [{"id": "a", "arrival": 17}]),
        "edge_delete_newest": ([a, b, o("c", "2017-09-09 12:00:00", 20, price, sku)], [],
                               [{"id": "b", "arrival": 17}]),
        # New: a deleted old order and a late order of the same amount, same month, same
        # load; the newest order is untouched, so monthly_totals and newest_matches both pass.
        "edge_delete_hidden_by_late": ([a, b, o("c", "2017-09-03 12:00:00", 17.5, price, sku)], [],
                                       [{"id": "a", "arrival": 17}]),
        # New: two corrections in the same month that cancel (+300, -300), same load.
        "edge_corrections_cancel": ([o("a", "2017-09-03 12:00:00", 3.5, big, sku),
                                     o("b", "2017-09-04 12:00:00", 4.5, big, sku),
                                     o("c", "2017-09-11 12:00:00", 11.5, big, sku)],
                                    [{"id": "a", "arrival": 20, "sub": big + 300},
                                     {"id": "b", "arrival": 20, "sub": big - 300}], []),
        # Control: nothing goes wrong.
        "edge_clean": ([a, b, o("c", "2017-09-18 12:00:00", 18.5, price, sku)], [], []),
    }


def run_history(name, project, template, orders, corrections, deletes):
    db = os.path.join(OUT, f"{name}.duckdb")
    shutil.copy(template, db)
    runs = []
    for b in range(len(e8.CUTOFF_DAYS)):
        e8.deliver(db, "deletes", orders, corrections, deletes, b)
        ok, _ = e8.dbt("run", "--select", "orders", db=db, project=project)
        fails = {k: bool(e8.query(db, sql)) for k, sql in CHEAP.items()}
        found = e8.query(db, LOCALIZE_SQL)
        fails["hash_localized"] = bool(found)
        wrong = e8.query(db, e8.ROW_LEVEL_SQL)
        hash_diff = e8.query(db, ROW_HASH_FULL_SQL)
        runs.append({"run": b, "dbt_ok": ok, "wrong": bool(wrong), "wrong_rows": len(wrong),
                     "hash_diff_rows": len(hash_diff), "localized_rows": len(found), "fails": fails})
    os.remove(db)
    return {"runs": runs}


def tally(cases):
    per_run = {k: Counter() for k in CHECKS}
    per_hist = {k: Counter() for k in CHECKS}
    loc = Counter()
    for case in cases.values():
        ever = any(r["wrong"] for r in case["runs"])
        for r in case["runs"]:
            loc["localized_equals_full_hash_scan" if r["localized_rows"] == r["hash_diff_rows"]
                else "localized_differs"] += 1
            for k in CHECKS:
                f = r["fails"][k]
                per_run[k]["wrong_caught" if r["wrong"] and f else "wrong_missed" if r["wrong"] else
                           "right_flagged" if f else "right_quiet"] += 1
        for k in CHECKS:
            if ever:
                per_hist[k]["histories_wrong"] += 1
                if any(r["wrong"] and r["fails"][k] for r in case["runs"]):
                    per_hist[k]["histories_caught"] += 1
    return {"per_run": {k: dict(v) for k, v in per_run.items()},
            "per_history": {k: dict(v) for k, v in per_hist.items()},
            "localization": dict(loc)}


def timed(c, sql, n=11):
    xs = []
    for _ in range(n):
        t0 = time.perf_counter()
        c.execute(sql).fetchall()
        xs.append(time.perf_counter() - t0)
    return round(statistics.median(xs) * 1000, 1)


def cost(scale):
    project = make_project(f"cost{scale}")
    db = e8.seeded_db(f"cost{scale}", project)
    if scale > 1:
        c = duckdb.connect(db)
        cols = "customer, ordered_at, store_id, subtotal, tax_paid, order_total, loaded_at"
        for k in range(1, scale):
            c.execute(f"insert into raw_orders select id || '-x{k}', {cols} from raw_orders where id not like '%-x%'")
        c.close()
    _, full = e8.dbt("run", "--select", "orders", "--full-refresh", db=db, project=project)
    c = duckdb.connect(db)
    # One deleted order, so every check has something to find.
    c.execute("delete from raw_orders where id = (select min(id) from raw_orders)")
    n = c.execute("select count(*) from orders").fetchone()[0]
    t = {k: timed(c, s) for k, s in {**CHEAP, "hash_localized": LOCALIZE_SQL,
                                      "row_level": e8.ROW_LEVEL_SQL}.items()}
    # What computing the hash costs: the same scan with and without it.
    t["scan_inlet_sum_total"] = timed(c, "select count(*), sum(order_total) from main.inlet_orders")
    t["scan_inlet_sum_hash"] = timed(c, "select count(*), sum(row_hash::hugeint) from main.inlet_orders")
    caught = {k: bool(c.execute(s).fetchall()) for k, s in {**CHEAP, "hash_localized": LOCALIZE_SQL}.items()}
    c.close()
    os.remove(db)
    shutil.rmtree(project, ignore_errors=True)
    return {"scale": scale, "orders": n, "median_ms": t, "full_refresh_s": round(full, 2),
            "one_delete_caught": caught}


def main():
    os.makedirs(OUT, exist_ok=True)
    os.makedirs(EVID, exist_ok=True)
    open(e8.LOG, "w").close()
    path = os.path.join(EVID, "results.json")
    res = json.load(open(path)) if os.path.exists(path) else {}
    res.update({"trials": TRIALS, "seeds": [2000, 2000 + TRIALS - 1], "row_hash": ROW_HASH})
    if PART in ("histories", "both"):
        project = make_project("watermark")
        template, products = e8.make_template("watermark", project)
        cases = edge_cases(products)
        for t in range(TRIALS):
            cases[f"deletes_seed{2000 + t}"] = e8.gen_trial(2000 + t, products, "deletes")
            cases[f"late_corrections_seed{2000 + t}"] = e8.gen_trial(2000 + t, products, "late_corrections")
        hist = res.setdefault("histories", {})
        for name, (o, c, d) in cases.items():
            if name in hist:
                continue
            hist[name] = run_history(name, project, template, o, c, d)
            r = hist[name]["runs"]
            print(name, "wrong_runs=%d" % sum(x["wrong"] for x in r),
                  {k: sum(x["fails"][k] for x in r) for k in CHECKS}, flush=True)
            res["summary"] = tally(hist)
            json.dump(res, open(path, "w"), indent=1)
    if PART in ("cost", "both"):
        for scale in (1, 10):
            key = f"cost_x{scale}"
            if key not in res:
                res[key] = cost(scale)
                print(key, res[key], flush=True)
                json.dump(res, open(path, "w"), indent=1)
    res["summary"] = tally(res.get("histories", {}))
    json.dump(res, open(path, "w"), indent=1)


if __name__ == "__main__":
    main()
