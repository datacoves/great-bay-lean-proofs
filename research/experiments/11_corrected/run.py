"""Experiment 11: the corrected `orders` model, against the original (Phase 9).

Every scenario runs twice on the same raw data: once with the repo's `orders.sql`
(unchanged) and once with the corrected model in `corrected/`. For each, the final
incremental table is compared row by row (every column) with a full refresh of a copy of the
same database. `research/lean/GreatBay/Corrected.lean` proves the corrected model equals a
full refresh after every run, under five assumptions; the last two scenarios break one
assumption each, to check the proof's conditions are needed.

Raw tables get the columns a real loader provides: `loaded_at` on orders and order items,
`updated_at` on products, supplies and stores. Baseline rows are loaded at L0 and the
dimensions are dated 2000-01-01. Each batch has its own load time.

Scenarios:
  late_items        an order is loaded before its items; a later order moves the watermark (F19)
  late_items_5d     the same, with 5 more days of orders before the items arrive
  late_order        an order arrives after a later order was loaded (F1)
  correction        an order already loaded is corrected (F7)
  price_change      JAF-002 rises from $11 to $12, effective 2017-09-02 (F19)
  supply_cost_change every JAF-002 supply costs 10 cents more, effective 2017-09-02 (F19)
  location_rename   Brooklyn becomes Brooklyn Heights, effective 2017-09-02 (F19)
  empty_first_run   the first build sees no orders (F8)
  backdated_change  assumption 4 broken: the price rise is dated 2017-08-15, before orders
                    already loaded
  future_dated      assumption 4 broken: an order dated 2017-09-05 is loaded on 09-01; a
                    later load moves the watermark past it; then the price changes on 09-03

Run from transform/ (after dbt deps):
  python ../research/experiments/11_corrected/run.py [scenario ...]
"""

import json, os, re, shutil, subprocess, sys
import duckdb

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "output")
PROJECT = os.getcwd()  # transform/
DBT = os.environ.get("DBT_BIN", "dbt")
LOG = os.path.join(OUT, "logs.txt")
ANSI = re.compile(r"\x1b\[[0-9;]*m")
MODELS = ["original", "corrected"]

L0 = "2017-09-01 00:00:00"   # baseline load: after every seed order (the last is 2017-08-31 19:32)
DIM0 = "2000-01-01 00:00:00"
STORE = "74d66a05-2e08-41d6-b743-e5fe5ba754b4"      # Philadelphia
BROOKLYN = "de4cda82-d821-4a4f-85f1-d88a6ea32fc2"
CUSTOMER = "bdf28d91-60ca-4e33-999d-2dee6c9a530f"
OLD_ORDER = "exp11-old"   # loaded in batch 1, then corrected


def L(day):
    return f"2017-09-{day:02d} 23:30:00"


def order(oid, ts, la, store=STORE):
    return ("order", (oid, CUSTOMER, ts, store, 1700, 102, 1802, la))


def items(oid, la):
    return ("items", [(oid + "-i1", oid, "JAF-002", la), (oid + "-i2", oid, "BEV-002", la)])


def sql(q):
    return ("sql", q)


LATE = "exp11-late"
B1_LATE = [order(LATE, "2017-09-01 09:15:00", L(1)),
           order("exp11-b", "2017-09-01 18:00:00", L(1)), items("exp11-b", L(1))]
B1 = [order("exp11-b", "2017-09-01 18:00:00", L(1)), items("exp11-b", L(1))]
C2 = [order("exp11-c", "2017-09-02 10:00:00", L(2)), items("exp11-c", L(2))]
EFF = "2017-09-02 00:00:00"

SCENARIOS = {
    "late_items": [B1_LATE, [items(LATE, L(2))] + C2],
    "late_items_5d": [B1_LATE,
                      [order("exp11-c", "2017-09-06 10:00:00", L(6)), items("exp11-c", L(6))],
                      [items(LATE, L(7)), order("exp11-d", "2017-09-07 10:00:00", L(7)),
                       items("exp11-d", L(7))]],
    "late_order": [B1, [order(LATE, "2017-09-01 09:00:00", L(2)), items(LATE, L(2))] + C2],
    "correction": [[order(OLD_ORDER, "2017-09-01 12:00:00", L(1)), items(OLD_ORDER, L(1))] + B1,
                   [sql(f"update raw_orders set order_total = 2438, tax_paid = 136, subtotal = 2302, "
                        f"loaded_at = '{L(2)}' where id = '{OLD_ORDER}'")] + C2],
    "price_change": [B1, [sql(f"update raw_products set price = 1200, updated_at = '{EFF}' "
                              f"where sku = 'JAF-002'")] + C2],
    "supply_cost_change": [B1, [sql(f"update raw_supplies set cost = cost + 10, updated_at = '{EFF}' "
                                    f"where sku = 'JAF-002'")] + C2],
    "location_rename": [[order("exp11-b", "2017-09-01 18:00:00", L(1), BROOKLYN), items("exp11-b", L(1))],
                        [sql(f"update raw_stores set name = 'Brooklyn Heights', updated_at = '{EFF}' "
                             f"where id = '{BROOKLYN}'"),
                         order("exp11-c", "2017-09-02 10:00:00", L(2), BROOKLYN), items("exp11-c", L(2))]],
    "empty_first_run": [[sql("insert into raw_orders select * from exp11_hold")] + B1, C2],
    "backdated_change": [B1, [sql("update raw_products set price = 1200, updated_at = '2017-08-15 00:00:00' "
                                  "where sku = 'JAF-002'")] + C2],
    "future_dated": [[order("exp11-future", "2017-09-05 12:00:00", L(1)), items("exp11-future", L(1))] + B1,
                     C2,
                     [sql("update raw_products set price = 1200, updated_at = '2017-09-03 00:00:00' "
                          "where sku = 'JAF-002'"),
                      order("exp11-d", "2017-09-03 10:00:00", L(3)), items("exp11-d", L(3))]],
}

NUMERIC = ["count_items", "count_food_items", "count_drink_items", "subtotal",
           "subtotal_food_items", "subtotal_drink_items", "order_cost", "order_total"]


def log(text):
    with open(LOG, "a") as f:
        f.write(text)


def replace_once(path, old, new):
    s = open(path).read()
    assert s.count(old) == 1, f"anchor not found once in {path}: {old[:60]}"
    open(path, "w").write(s.replace(old, new))


def make_project(name, model):
    dst = os.path.join(OUT, name, model, "project")
    shutil.copytree(PROJECT, dst, ignore=shutil.ignore_patterns("target", "logs", "*.duckdb"))
    if model == "corrected":
        src = os.path.join(HERE, "corrected")
        shutil.copy(os.path.join(src, "orders.sql"), os.path.join(dst, "models", "L2_bays", "orders.sql"))
        shutil.copytree(os.path.join(src, "snapshots"), os.path.join(dst, "snapshots"), dirs_exist_ok=True)
        os.makedirs(os.path.join(dst, "tests"), exist_ok=True)
        shutil.copy(os.path.join(src, "assert_orders_not_future_dated.sql"), os.path.join(dst, "tests"))
        replace_once(os.path.join(dst, "models", "L1_inlets", "inlet_orders.sql"),
                     "cast(ordered_at as {{ dbt.type_timestamp() }}) as ordered_at",
                     "cast(ordered_at as {{ dbt.type_timestamp() }}) as ordered_at,\n"
                     "        cast(loaded_at as {{ dbt.type_timestamp() }}) as loaded_at")
        replace_once(os.path.join(dst, "models", "L1_inlets", "inlet_order_items.sql"),
                     "cast(sku as {{ dbt.type_string() }}) as product_id",
                     "cast(sku as {{ dbt.type_string() }}) as product_id,\n"
                     "        cast(loaded_at as {{ dbt.type_timestamp() }}) as loaded_at")
    return dst


def dbt(*args, db, project):
    env = dict(os.environ, GB_DB=db, DBT_SCHEMA="main", DBT_PROFILES_DIR=project)
    r = subprocess.run([DBT, *args, "--project-dir", project], env=env, capture_output=True, text=True)
    log(f"\n$ [{os.path.relpath(project, OUT)}] GB_DB={os.path.basename(db)} {DBT} {' '.join(args)}\n"
        + r.stdout + r.stderr)
    out = ANSI.sub("", r.stdout)
    summary = [l for l in out.splitlines() if "Done. PASS=" in l]
    failed = [l.split("FAIL", 1)[-1].strip() for l in out.splitlines()
              if (" FAIL " in l or " ERROR " in l) and "Done." not in l]
    return {"returncode": r.returncode,
            "summary": summary[-1].split("  ", 1)[-1] if summary else out[-400:],
            "failed": failed}


def template():
    """Seed once, add the loader's columns, and keep the DB as a template."""
    path = os.path.join(OUT, "template.duckdb")
    if os.path.exists(path):
        return path
    project = make_project("_template", "original")
    res = dbt("seed", db=path, project=project)
    assert res["returncode"] == 0, res
    c = duckdb.connect(path)
    c.execute(f"alter table raw_orders add column loaded_at timestamp default '{L0}'")
    c.execute(f"alter table raw_items add column loaded_at timestamp default '{L0}'")
    for t in ("raw_products", "raw_supplies", "raw_stores"):
        c.execute(f"alter table {t} add column updated_at timestamp default '{DIM0}'")
    c.close()
    return path


def apply(db, batch):
    c = duckdb.connect(db)
    for kind, arg in batch:
        if kind == "order":
            c.execute("insert into raw_orders (id, customer, ordered_at, store_id, subtotal, tax_paid, "
                      "order_total, loaded_at) values (?, ?, ?, ?, ?, ?, ?, ?)", list(arg))
        elif kind == "items":
            c.executemany("insert into raw_items (id, order_id, sku, loaded_at) values (?, ?, ?, ?)", arg)
        else:
            n = c.execute(arg).fetchall()[0][0]
            assert n >= 1, f"no rows changed: {arg}"
    c.close()


def compare(inc_db, full_db):
    c = duckdb.connect()
    c.execute(f"attach '{inc_db}' as i (read_only)")
    c.execute(f"attach '{full_db}' as f (read_only)")
    cols = [r[0] for r in c.sql("select column_name from information_schema.columns "
                                "where table_catalog = 'i' and table_name = 'orders' "
                                "order by ordinal_position").fetchall()]
    sel = ", ".join(f"round({x}, 4) as {x}" if x in NUMERIC else x for x in cols)
    only_full = c.sql(f"select {sel} from f.orders except select {sel} from i.orders").fetchall()
    only_inc = c.sql(f"select {sel} from i.orders except select {sel} from f.orders").fetchall()
    k = cols.index("order_id")
    ids = sorted({r[k] for r in only_full} | {r[k] for r in only_inc})
    tot = {}
    for side in ("i", "f"):
        row = c.sql("select count(*), " + ", ".join(f"round(sum({x}), 2)" for x in NUMERIC)
                    + f", count(distinct location_name) from {side}.orders").fetchall()[0]
        tot[side] = dict(zip(["rows"] + NUMERIC + ["location_names"], row))
    diff = {k2: (round(tot["f"][k2] - tot["i"][k2], 2)
                 if tot["f"][k2] is not None and tot["i"][k2] is not None
                 else [tot["i"][k2], tot["f"][k2]]) for k2 in tot["f"]}
    watch = {side: c.sql(f"select order_id, ordered_at::varchar, count_items, round(subtotal, 2), "
                         f"round(order_cost, 2), round(order_total, 2), location_name from {side}.orders "
                         f"where order_id like 'exp11-%' order by order_id").fetchall() for side in ("i", "f")}
    c.close()
    return {"rows_differing": len(ids), "example_ids": ids[:5], "incremental_totals": tot["i"],
            "full_refresh_totals": tot["f"], "difference_full_minus_incremental": diff,
            "exp11_orders": watch}


def run_one(name, model, batches, tmpl):
    project = make_project(name, model)
    inc_db = os.path.join(OUT, name, model, "incremental.duckdb")
    full_db = os.path.join(OUT, name, model, "full_refresh.duckdb")
    shutil.copy(tmpl, inc_db)
    if name == "empty_first_run":
        c = duckdb.connect(inc_db)
        c.execute("create table exp11_hold as select * from raw_orders")
        c.execute("delete from raw_orders")
        c.close()
    res = {"builds": []}
    res["baseline_build"] = dbt("build", "--exclude", "resource_type:seed", db=inc_db, project=project)
    for batch in batches:
        apply(inc_db, batch)
        res["builds"].append(dbt("build", "--exclude", "resource_type:seed", db=inc_db, project=project))
    shutil.copy(inc_db, full_db)
    res["full_refresh_build"] = dbt("build", "--exclude", "resource_type:seed", "--full-refresh",
                                    db=full_db, project=project)
    res["comparison"] = compare(inc_db, full_db)
    return res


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
            r = run_one(name, model, SCENARIOS[name], tmpl)
            results[name][model] = r
            json.dump(results, open(path, "w"), indent=2, default=str)
            cmp_ = r["comparison"]
            print(name, model, "rows differing:", cmp_["rows_differing"],
                  json.dumps({k: v for k, v in cmp_["difference_full_minus_incremental"].items() if v},
                             default=str),
                  [b["summary"] for b in r["builds"]], [b["failed"] for b in r["builds"]], flush=True)


if __name__ == "__main__":
    sys.exit(main())
