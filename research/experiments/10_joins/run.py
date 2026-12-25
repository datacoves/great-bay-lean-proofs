"""Experiment 10: changes in the joined tables never reach orders already loaded (Phase 8c).

`orders` reads five tables (orders, order items, products, supplies, locations), but its
incremental filter looks only at `ordered_at` in the orders table. This experiment changes
each of the other inputs after an order is loaded and compares the incremental table with a
full refresh of the same data.

Deterministic. Each scenario runs on its own temporary copy of the dbt project under
output/, so the repo's `orders.sql` is never modified. Steps per scenario:
  1. fresh DB: dbt seed, dbt build (baseline)
  2. for each batch: change the raw tables, then an incremental dbt build (models and all tests)
  3. copy of the final DB: full refresh, as the reference
  4. compare `orders` row by row (every column) and the totals of the joined columns

Scenarios (filter, batches):
  late_items            original filter; an order loaded without items, items arrive next run
  late_items_lookback   the same with a 3-day lookback (expected to catch it)
  late_items_5d         3-day lookback; the items arrive after 5 more days of orders
  price_change          original filter; a product price changes after orders are loaded
  supply_cost_change    original filter; a supply cost changes
  location_rename       original filter; a store is renamed

Run from transform/ (after dbt deps):  python ../research/experiments/10_joins/run.py [scenario ...]
"""

import json, os, re, shutil, subprocess, sys
import duckdb

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "output")
PROJECT = os.getcwd()  # transform/
DBT = os.environ.get("DBT_BIN", "dbt")
LOG = os.path.join(OUT, "logs.txt")
ANSI = re.compile(r"\x1b\[[0-9;]*m")

ORIGINAL_FILTER = "where ordered_at >= (select max(ordered_at) from {{ this }})"
LOOKBACK_FILTER = "where ordered_at >= (select max(ordered_at) - interval 3 day from {{ this }})"

# Watermark after the baseline is max(ordered_at) = 2017-08-31 19:32.
STORE = "74d66a05-2e08-41d6-b743-e5fe5ba754b4"      # Philadelphia
BROOKLYN = "de4cda82-d821-4a4f-85f1-d88a6ea32fc2"
CUSTOMER = "bdf28d91-60ca-4e33-999d-2dee6c9a530f"


def order(oid, ts, store=STORE):
    # 2 items: JAF-002 (1100) + BEV-002; amounts are the source's own and do not depend on items.
    return ("order", (oid, CUSTOMER, ts, store, 1700, 102, 1802))


def items(oid):
    return ("items", [(oid + "-i1", oid, "JAF-002"), (oid + "-i2", oid, "BEV-002")])


LATE = "exp10-late-items"
B2_LATE = [order(LATE, "2017-09-01 09:15:00"),                      # loaded with no items
           order("exp10-b", "2017-09-01 18:00:00"), items("exp10-b")]  # moves the watermark past it

SCENARIOS = {
    "late_items": (ORIGINAL_FILTER, [
        B2_LATE,
        [items(LATE), order("exp10-c", "2017-09-02 10:00:00"), items("exp10-c")],
    ]),
    "late_items_lookback": (LOOKBACK_FILTER, [
        B2_LATE,
        [items(LATE), order("exp10-c", "2017-09-02 10:00:00"), items("exp10-c")],
    ]),
    "late_items_5d": (LOOKBACK_FILTER, [
        B2_LATE,
        [order("exp10-c", "2017-09-06 10:00:00"), items("exp10-c")],
        [items(LATE), order("exp10-d", "2017-09-07 10:00:00"), items("exp10-d")],
    ]),
    "price_change": (ORIGINAL_FILTER, [
        [order("exp10-b", "2017-09-01 18:00:00"), items("exp10-b")],
        [("sql", "update raw_products set price = 1200 where sku = 'JAF-002'"),
         order("exp10-c", "2017-09-02 10:00:00"), items("exp10-c")],
    ]),
    "supply_cost_change": (ORIGINAL_FILTER, [
        [order("exp10-b", "2017-09-01 18:00:00"), items("exp10-b")],
        [("sql", "update raw_supplies set cost = cost + 10 where sku = 'JAF-002'"),
         order("exp10-c", "2017-09-02 10:00:00"), items("exp10-c")],
    ]),
    "location_rename": (ORIGINAL_FILTER, [
        [order("exp10-b", "2017-09-01 18:00:00", BROOKLYN), items("exp10-b")],
        [("sql", f"update raw_stores set name = 'Brooklyn Heights' where id = '{BROOKLYN}'"),
         order("exp10-c", "2017-09-02 10:00:00", BROOKLYN), items("exp10-c")],
    ]),
}

NUMERIC = ["count_items", "count_food_items", "count_drink_items", "subtotal",
           "subtotal_food_items", "subtotal_drink_items", "order_cost", "order_total"]


def make_project(name, filt):
    dst = os.path.join(OUT, name, "project")
    shutil.copytree(PROJECT, dst, ignore=shutil.ignore_patterns("target", "logs", "*.duckdb"))
    path = os.path.join(dst, "models", "L2_bays", "orders.sql")
    sql = open(path).read()
    assert sql.count(ORIGINAL_FILTER) == 1, "orders.sql no longer matches the baseline"
    open(path, "w").write(sql.replace(ORIGINAL_FILTER, filt))
    return dst


def dbt(*args, db, project):
    env = dict(os.environ, GB_DB=db, DBT_SCHEMA="main", DBT_PROFILES_DIR=project)
    cmd = [DBT, *args, "--project-dir", project]
    with open(LOG, "a") as f:
        f.write(f"\n$ [{os.path.basename(os.path.dirname(project))}] GB_DB={os.path.basename(db)} {DBT} {' '.join(args)}\n")
        r = subprocess.run(cmd, env=env, capture_output=True, text=True)
        f.write(r.stdout + r.stderr)
    out = ANSI.sub("", r.stdout)
    summary = [l for l in out.splitlines() if "Done. PASS=" in l]
    failed = [l.split("FAIL", 1)[-1].strip() for l in out.splitlines() if " FAIL " in l and "Done." not in l]
    return {"returncode": r.returncode,
            "summary": summary[-1].split("  ", 1)[-1] if summary else out[-400:],
            "failed_tests": failed}


def apply(db, batch):
    c = duckdb.connect(db)
    for kind, arg in batch:
        if kind == "order":
            c.execute("insert into raw_orders values (?, ?, ?, ?, ?, ?, ?)", list(arg))
        elif kind == "items":
            c.executemany("insert into raw_items values (?, ?, ?)", arg)
        else:
            n = c.execute(arg).fetchall()[0][0]
            assert n >= 1, f"no rows changed: {arg}"
    c.close()


def compare(inc_db, full_db):
    c = duckdb.connect()
    c.execute(f"attach '{inc_db}' as i (read_only)")
    c.execute(f"attach '{full_db}' as f (read_only)")
    cols = [r[0] for r in c.sql("select column_name from information_schema.columns "
                                "where table_catalog = 'i' and table_name = 'orders' order by ordinal_position").fetchall()]
    sel = ", ".join(f"round({x}, 4) as {x}" if x in NUMERIC else x for x in cols)
    only_full = c.sql(f"select {sel} from f.orders except select {sel} from i.orders").fetchall()
    only_inc = c.sql(f"select {sel} from i.orders except select {sel} from f.orders").fetchall()
    changed_ids = sorted({r[cols.index('order_id')] for r in only_full} | {r[cols.index('order_id')] for r in only_inc})
    tot = {}
    for side in ("i", "f"):
        row = c.sql(f"select count(*), " + ", ".join(f"round(sum({x}), 2)" for x in NUMERIC)
                    + f", count(distinct location_name) from {side}.orders").fetchall()[0]
        tot[side] = dict(zip(["rows"] + NUMERIC + ["location_names"], row))
    diff = {k: (round(tot["f"][k] - tot["i"][k], 2) if tot["f"][k] is not None and tot["i"][k] is not None
                else [tot["i"][k], tot["f"][k]]) for k in tot["f"]}
    names = c.sql("select location_name, count(*) from i.orders group by 1 order by 1").fetchall()
    late = {side: c.sql(f"select count_items, round(subtotal, 2), round(order_cost, 2), is_food_order "
                        f"from {side}.orders where order_id = '{LATE}'").fetchall() for side in ("i", "f")}
    c.close()
    return {"rows_differing": len(changed_ids), "example_ids": changed_ids[:5],
            "incremental_totals": tot["i"], "full_refresh_totals": tot["f"],
            "difference_full_minus_incremental": diff,
            "incremental_location_names": names, "late_order": late}


def run_scenario(name, filt, batches):
    project = make_project(name, filt)
    inc_db = os.path.join(OUT, name, "incremental.duckdb")
    full_db = os.path.join(OUT, name, "full_refresh.duckdb")
    res = {"lookback_days": 3 if filt == LOOKBACK_FILTER else 0, "builds": []}
    res["seed"] = dbt("seed", db=inc_db, project=project)
    res["baseline_build"] = dbt("build", "--exclude", "resource_type:seed", db=inc_db, project=project)
    for batch in batches:
        apply(inc_db, batch)
        res["builds"].append(dbt("build", "--exclude", "resource_type:seed", db=inc_db, project=project))
    shutil.copy(inc_db, full_db)
    res["full_refresh_build"] = dbt("build", "--exclude", "resource_type:seed", "--full-refresh", db=full_db, project=project)
    res["comparison"] = compare(inc_db, full_db)
    return res


def main():
    only = sys.argv[1:] or list(SCENARIOS)
    os.makedirs(OUT, exist_ok=True)
    path = os.path.join(OUT, "results.json")
    results = json.load(open(path)) if os.path.exists(path) else {}
    for name in only:
        shutil.rmtree(os.path.join(OUT, name), ignore_errors=True)
        results[name] = run_scenario(name, *SCENARIOS[name])
        json.dump(results, open(path, "w"), indent=2, default=str)
        cmp_ = results[name]["comparison"]
        print(name, "rows differing:", cmp_["rows_differing"], json.dumps(cmp_["difference_full_minus_incremental"], default=str),
              [b["summary"] for b in results[name]["builds"]], [b["failed_tests"] for b in results[name]["builds"]], flush=True)


if __name__ == "__main__":
    sys.exit(main())
