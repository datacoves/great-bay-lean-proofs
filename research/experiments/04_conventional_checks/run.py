"""Experiment 04: what conventional checks catch, and what they cost (Phase 3).

Three kinds of check, each run against the known defects:
  F1/F5  late order dropped by the watermark filter
  F7     correction to an order already loaded, ignored
  F2     food and drink subtotals swapped

Parts (each on its own copy of the dbt project under output/; the repo's
orders.sql is never modified):

  unit      dbt unit tests (dbt >= 1.8) with small fixed inputs, one per defect.
            Run against: original model, 3-day lookback, and a sanity variant
            (no incremental filter, subtotals un-swapped) that should pass all
            three, to show the tests themselves are right.
  diff      Full-refresh comparison on the full seed data: one batch with an
            on-time order, a 2-day and an 11-day late order, and a 31-day-old
            correction. Times the incremental run, the full refresh and the
            diff query, and counts rows each one reads.
  property  Randomised property test: incremental result == full refresh.
            Small random sources (fixed seeds), delivered in 4 batches with
            random late arrivals and corrections. No shrinking.

Run from transform/ (after dbt seed works and dbt deps):
  python ../research/experiments/04_conventional_checks/run.py            # all parts
  python ../research/experiments/04_conventional_checks/run.py property   # one part
"""

import json, os, random, re, shutil, subprocess, sys, time
import duckdb

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "output")
PROJECT = os.getcwd()  # transform/
DBT = os.environ.get("DBT_BIN", "dbt")
LOG = os.path.join(OUT, "logs.txt")
ANSI = re.compile(r"\x1b\[[0-9;]*m")

ORIGINAL_FILTER = "where ordered_at >= (select max(ordered_at) from {{ this }})"
LOOKBACK_FILTER = "where ordered_at >= (select max(ordered_at) - interval 3 day from {{ this }})"
SWAPPED = ("""                when products.is_food_item = 1 then products.product_price
                else 0
            end
        ) as subtotal_drink_items""", """                when products.is_drink_item = 1 then products.product_price
                else 0
            end
        ) as subtotal_food_items""")
UNSWAPPED = (SWAPPED[0].replace("subtotal_drink_items", "subtotal_food_items"),
             SWAPPED[1].replace("subtotal_food_items", "subtotal_drink_items"))

STORE = "74d66a05-2e08-41d6-b743-e5fe5ba754b4"
CUSTOMER = "bdf28d91-60ca-4e33-999d-2dee6c9a530f"

UNIT_TESTS = """version: 2

unit_tests:
  - name: ut_late_order_is_loaded
    description: "An order placed 11 days before the watermark arrives late. It must be loaded."
    model: orders
    overrides:
      macros:
        is_incremental: true
    given:
      - input: this
        rows:
          - {order_id: o_wm, ordered_at: "2017-08-31 19:32:00", order_total: 10.6}
      - input: ref('inlet_orders')
        rows:
          - {order_id: o_wm, location_id: L1, customer_id: c1, order_total: 10.6, tax_paid: 0.6, ordered_at: "2017-08-31 19:32:00"}
          - {order_id: o_late, location_id: L1, customer_id: c1, order_total: 10.6, tax_paid: 0.6, ordered_at: "2017-08-20 10:00:00"}
          - {order_id: o_new, location_id: L1, customer_id: c1, order_total: 10.6, tax_paid: 0.6, ordered_at: "2017-09-01 09:15:00"}
      - input: ref('inlet_order_items')
        rows:
          - {order_item_id: i1, order_id: o_wm, product_id: JAF-001}
      - input: ref('inlet_products')
        rows:
          - {product_id: JAF-001, product_price: 10.0, is_food_item: 1, is_drink_item: 0}
      - input: ref('inlet_locations')
        rows:
          - {location_id: L1, location_name: Philadelphia}
      - input: ref('inlet_supplies')
        rows:
          - {product_id: JAF-001, supply_cost: 1.0}
    expect:
      rows:
        - {order_id: o_wm}
        - {order_id: o_late}
        - {order_id: o_new}

  - name: ut_correction_is_applied
    description: "The source re-states an order loaded 31 days before the watermark. The new amount must be loaded."
    model: orders
    overrides:
      macros:
        is_incremental: true
    given:
      - input: this
        rows:
          - {order_id: o_wm, ordered_at: "2017-08-31 19:32:00", order_total: 10.6}
          - {order_id: o_old, ordered_at: "2017-07-31 07:00:00", order_total: 4.24}
      - input: ref('inlet_orders')
        rows:
          - {order_id: o_wm, location_id: L1, customer_id: c1, order_total: 10.6, tax_paid: 0.6, ordered_at: "2017-08-31 19:32:00"}
          - {order_id: o_old, location_id: L1, customer_id: c1, order_total: 10.6, tax_paid: 0.6, ordered_at: "2017-07-31 07:00:00"}
      - input: ref('inlet_order_items')
        rows:
          - {order_item_id: i1, order_id: o_wm, product_id: JAF-001}
      - input: ref('inlet_products')
        rows:
          - {product_id: JAF-001, product_price: 10.0, is_food_item: 1, is_drink_item: 0}
      - input: ref('inlet_locations')
        rows:
          - {location_id: L1, location_name: Philadelphia}
      - input: ref('inlet_supplies')
        rows:
          - {product_id: JAF-001, supply_cost: 1.0}
    expect:
      rows:
        - {order_id: o_wm, order_total: 10.6}
        - {order_id: o_old, order_total: 10.6}

  - name: ut_food_and_drink_subtotals
    description: "One food item at 5.00 and one drink at 3.00. Food subtotal must be 5.00, drink 3.00."
    model: orders
    overrides:
      macros:
        is_incremental: false
    given:
      - input: ref('inlet_orders')
        rows:
          - {order_id: o1, location_id: L1, customer_id: c1, order_total: 8.48, tax_paid: 0.48, ordered_at: "2017-08-01 10:00:00"}
      - input: ref('inlet_order_items')
        rows:
          - {order_item_id: i1, order_id: o1, product_id: JAF-001}
          - {order_item_id: i2, order_id: o1, product_id: BEV-001}
      - input: ref('inlet_products')
        rows:
          - {product_id: JAF-001, product_price: 5.0, is_food_item: 1, is_drink_item: 0}
          - {product_id: BEV-001, product_price: 3.0, is_food_item: 0, is_drink_item: 1}
      - input: ref('inlet_locations')
        rows:
          - {location_id: L1, location_name: Philadelphia}
      - input: ref('inlet_supplies')
        rows:
          - {product_id: JAF-001, supply_cost: 1.0}
    expect:
      rows:
        - {order_id: o1, subtotal_food_items: 5.0, subtotal_drink_items: 3.0, subtotal: 8.0}
"""


def log(text):
    with open(LOG, "a") as f:
        f.write(text)


def make_project(name, filt, unswap=False, unit=False):
    dst = os.path.join(OUT, name, "project")
    shutil.rmtree(os.path.join(OUT, name), ignore_errors=True)
    shutil.copytree(PROJECT, dst, ignore=shutil.ignore_patterns("target", "logs", "*.duckdb"))
    path = os.path.join(dst, "models", "L2_bays", "orders.sql")
    sql = open(path).read()
    assert ORIGINAL_FILTER in sql and SWAPPED[0] in sql and SWAPPED[1] in sql, "orders.sql no longer matches the baseline"
    sql = sql.replace(ORIGINAL_FILTER, filt)
    if unswap:
        sql = sql.replace(SWAPPED[0], UNSWAPPED[0]).replace(SWAPPED[1], UNSWAPPED[1])
    open(path, "w").write(sql)
    if unit:
        open(os.path.join(dst, "models", "L2_bays", "_orders_unit_tests.yml"), "w").write(UNIT_TESTS)
    return dst


def dbt(*args, db, project):
    env = dict(os.environ, GB_DB=db, DBT_SCHEMA="main", DBT_PROFILES_DIR=project)
    t0 = time.time()
    r = subprocess.run([DBT, *args, "--project-dir", project], env=env, capture_output=True, text=True)
    secs = round(time.time() - t0, 2)
    out = ANSI.sub("", r.stdout + r.stderr)
    log(f"\n$ [{os.path.basename(os.path.dirname(project))}] GB_DB={os.path.basename(db)} dbt {' '.join(args)}  ({secs}s)\n{out}")
    summary = [l for l in out.splitlines() if "Done. PASS=" in l]
    failed = [l.split("FAIL", 1)[-1].strip() for l in out.splitlines() if " FAIL " in l and "Done." not in l]
    passed = [l.split("PASS", 1)[-1].strip() for l in out.splitlines() if " PASS " in l and "Done." not in l]
    return {"returncode": r.returncode, "seconds": secs,
            "summary": summary[-1].split("  ", 1)[-1] if summary else out[-400:],
            "failed": failed, "passed": passed}


_RUNNER = None


def dbt_inproc(*args, db, project):
    """In-process dbt (dbtRunner) for the property test: avoids paying Python and
    dbt start-up on every one of its many small runs. Returns only success."""
    global _RUNNER
    from dbt.cli.main import dbtRunner
    _RUNNER = _RUNNER or dbtRunner()
    os.environ.update(GB_DB=db, DBT_SCHEMA="main", DBT_PROFILES_DIR=project)
    t0 = time.time()
    r = _RUNNER.invoke([*args, "--project-dir", project, "--quiet"])
    # Release dbt-duckdb's in-process handle on the database file, so the next
    # trial (and the comparison) can open it.
    from dbt.adapters.duckdb.connections import DuckDBConnectionManager
    DuckDBConnectionManager.close_all_connections()
    log(f"\n$ [{os.path.basename(os.path.dirname(project))}] GB_DB={os.path.basename(db)} dbt {' '.join(args)} (in-process, {round(time.time() - t0, 2)}s) success={r.success}\n")
    return 0 if r.success else 1


def q(db, sql, params=None):
    c = duckdb.connect(db)
    r = c.execute(sql, params or []).fetchall()
    c.close()
    return r


# ---------------------------------------------------------------- part: unit
UNIT_SCENARIOS = {
    "unit_original": (ORIGINAL_FILTER, False),
    "unit_lookback": (LOOKBACK_FILTER, False),
    "unit_sanity_no_filter_unswapped": ("", True),
}


def part_unit():
    res = {}
    for name, (filt, unswap) in UNIT_SCENARIOS.items():
        project = make_project(name, filt, unswap=unswap, unit=True)
        db = os.path.join(OUT, name, "db.duckdb")
        r = {"seed": dbt("seed", db=db, project=project),
             "build_models": dbt("run", db=db, project=project)}
        r["unit_tests"] = dbt("test", "--select", "test_type:unit", db=db, project=project)
        res[name] = r
        print(name, r["unit_tests"]["summary"], r["unit_tests"]["failed"], flush=True)
    return res


# ---------------------------------------------------------------- part: diff
DIFF_SQL = """
with inc as (select order_id, round(cast(order_total as double), 2) t, round(cast(subtotal_food_items as double), 2) f
             from inc_db.orders),
     ful as (select order_id, round(cast(order_total as double), 2) t, round(cast(subtotal_food_items as double), 2) f
             from full_db.orders)
select 'missing_or_different_in_incremental' side, order_id from (select * from ful except select * from inc)
union all
select 'extra_or_different_in_incremental', order_id from (select * from inc except select * from ful)
order by 1, 2
"""


def part_diff():
    name = "diff_original"
    project = make_project(name, ORIGINAL_FILTER)
    inc_db = os.path.join(OUT, name, "incremental.duckdb")
    full_db = os.path.join(OUT, name, "full_refresh.duckdb")
    res = {"seed": dbt("seed", db=inc_db, project=project),
           "baseline_run": dbt("run", db=inc_db, project=project)}
    c = duckdb.connect(inc_db)
    wm = c.sql("select max(ordered_at) from orders").fetchall()[0][0]
    c.executemany("insert into raw_orders values (?, ?, ?, ?, ?, ?, ?)", [
        ("exp04-ontime", CUSTOMER, "2017-09-01 09:15:00", STORE, 1700, 102, 1802),
        ("exp04-late2d", CUSTOMER, "2017-08-29 12:00:00", STORE, 1100, 66, 1166),
        ("exp04-late11d", CUSTOMER, "2017-08-20 12:00:00", STORE, 2100, 126, 2226),
    ])
    c.executemany("insert into raw_items values (?, ?, ?)", [
        ("exp04-i1", "exp04-ontime", "JAF-002"), ("exp04-i2", "exp04-late2d", "BEV-002"),
        ("exp04-i3", "exp04-late11d", "JAF-002")])
    n = c.execute("update raw_orders set subtotal = 1000, tax_paid = 60, order_total = 1060 "
                  "where id = '930d6f58-fc46-4cfb-a282-279444807ee2' and ordered_at = '2017-07-31 07:00:00'").fetchall()[0][0]
    assert n == 1
    source_rows = c.sql("select count(*) from raw_orders").fetchall()[0][0]
    inc_rows_read = c.sql(f"select count(*) from raw_orders where ordered_at >= '{wm}'").fetchall()[0][0]
    c.close()
    shutil.copy(inc_db, full_db)
    res["incremental_run"] = dbt("run", "--select", "orders", db=inc_db, project=project)
    res["full_refresh_run"] = dbt("run", "--select", "orders", "--full-refresh", db=full_db, project=project)
    c = duckdb.connect()
    c.execute(f"attach '{inc_db}' as inc_db (read_only)")
    c.execute(f"attach '{full_db}' as full_db (read_only)")
    t0 = time.time()
    rows = c.execute(DIFF_SQL).fetchall()
    res["diff_seconds"] = round(time.time() - t0, 3)
    c.close()
    res["diff_rows"] = [list(r) for r in rows]
    res["rows_read"] = {"source_orders": source_rows, "incremental_orders_selected": inc_rows_read,
                        "full_refresh_orders_selected": source_rows,
                        "diff_rows_compared": source_rows * 2}
    res["watermark"] = str(wm)
    print(name, json.dumps(res["diff_rows"]), res["incremental_run"]["seconds"], res["full_refresh_run"]["seconds"], flush=True)
    return res


# ---------------------------------------------------------------- part: property
TRIALS = int(os.environ.get("EXP04_TRIALS", "10"))
ORDERS_PER_TRIAL = 12
CUTOFF_DAYS = [8, 16, 24, 31]  # batch b delivers everything that has "arrived" by 2017-09-<cutoff>


def make_template():
    project = make_project("property_template", ORIGINAL_FILTER)
    db = os.path.join(OUT, "property_template", "template.duckdb")
    dbt("seed", db=db, project=project)
    dbt("run", "--select", "+orders", "--exclude", "orders", db=db, project=project)  # create the inlet views
    c = duckdb.connect(db)
    c.execute("delete from raw_items")
    c.execute("delete from raw_orders")
    products = c.sql("select sku, price from raw_products order by sku").fetchall()
    c.close()
    return db, products


def gen_trial(rng, trial, products):
    """Orders in September 2017, each with an arrival day; some corrected later."""
    orders, corrections = [], []
    for i in range(ORDERS_PER_TRIAL):
        day = rng.uniform(1, 30)
        ts = f"2017-09-{int(day):02d} {int((day % 1) * 24):02d}:{rng.randint(0, 59):02d}:00"
        late = rng.random() < 0.25
        arrival = day + (rng.uniform(1, 15) if late else 0)
        items = [rng.choice(products) for _ in range(rng.randint(1, 3))]
        sub = sum(p for _, p in items)
        tax = round(sub * 0.06)
        oid = f"t{trial}-o{i}"
        orders.append({"id": oid, "ts": ts, "day": day, "arrival": arrival, "late_days": round(arrival - day, 2),
                       "sub": sub, "tax": tax, "items": [s for s, _ in items]})
        if rng.random() < 0.15:
            corrections.append({"id": oid, "arrival": arrival + rng.uniform(1, 20), "sub": sub + 500,
                                "tax": round((sub + 500) * 0.06)})
    return orders, corrections


def batch_of(arrival):
    for b, cut in enumerate(CUTOFF_DAYS):
        if arrival < cut:
            return b
    return None  # arrives after the last batch: never delivered


def deliver(db, orders, corrections, b):
    c = duckdb.connect(db)
    for o in orders:
        if batch_of(o["arrival"]) == b:
            c.execute("insert into raw_orders values (?, ?, ?, ?, ?, ?, ?)",
                      [o["id"], CUSTOMER, o["ts"], STORE, o["sub"], o["tax"], o["sub"] + o["tax"]])
            for k, sku in enumerate(o["items"]):
                c.execute("insert into raw_items values (?, ?, ?)", [f"{o['id']}-i{k}", o["id"], sku])
    for x in corrections:
        if batch_of(x["arrival"]) == b:
            c.execute("update raw_orders set subtotal = ?, tax_paid = ?, order_total = ? where id = ?",
                      [x["sub"], x["tax"], x["sub"] + x["tax"], x["id"]])
    c.close()


def property_scenario(name, filt, template, products):
    project = make_project(name, filt)
    res = {"trials": [], "failures": 0}
    for trial in range(TRIALS):
        rng = random.Random(1000 + trial)
        ords, corrections = gen_trial(rng, trial, products)
        db = os.path.join(OUT, name, f"trial{trial}.duckdb")
        shutil.copy(template, db)
        t0 = time.time()
        runs = []
        for b in range(len(CUTOFF_DAYS)):
            deliver(db, ords, corrections, b)
            runs.append(dbt_inproc("run", "--select", "orders", db=db, project=project))
        full = db.replace(".duckdb", "_full.duckdb")
        shutil.copy(db, full)
        runs.append(dbt_inproc("run", "--select", "orders", "--full-refresh", db=full, project=project))
        c = duckdb.connect()
        c.execute(f"attach '{db}' as inc_db (read_only)")
        c.execute(f"attach '{full}' as full_db (read_only)")
        diff = [list(r) for r in c.execute(DIFF_SQL).fetchall()]
        c.close()
        assert all(rc == 0 for rc in runs), f"dbt failed in trial {trial}: {runs}"
        holds = not diff
        t = {"seed": 1000 + trial, "seconds": round(time.time() - t0, 1), "dbt_returncodes": runs,
             "property_holds": holds, "diff": diff,
             "late_orders": [(o["id"], o["late_days"]) for o in ords if o["late_days"] > 0 and batch_of(o["arrival"]) is not None],
             "corrections": [x["id"] for x in corrections if batch_of(x["arrival"]) is not None]}
        res["trials"].append(t)
        res["failures"] += 0 if holds else 1
        if not holds and "first_counterexample" not in res:
            res["first_counterexample"] = {"seed": 1000 + trial, "orders": ords, "corrections": corrections, "diff": diff}
        print(name, trial, "holds" if holds else f"FAILS {diff}", t["seconds"], flush=True)
        os.remove(full)
    res["total_seconds"] = round(sum(t["seconds"] for t in res["trials"]), 1)
    return res


def part_property():
    template, products = make_template()
    return {"property_original": property_scenario("property_original", ORIGINAL_FILTER, template, products),
            "property_lookback": property_scenario("property_lookback", LOOKBACK_FILTER, template, products)}


# ---------------------------------------------------------------- part: empty_start
def part_empty_start():
    """Found by the property test (trial seed 1001): the first run sees no orders.
    Deterministic reproduction: first run on an empty source, then the full seed
    orders arrive, then a second incremental run."""
    res = {}
    for name, filt in (("empty_start_original", ORIGINAL_FILTER), ("empty_start_lookback", LOOKBACK_FILTER)):
        project = make_project(name, filt)
        db = os.path.join(OUT, name, "db.duckdb")
        r = {"seed": dbt("seed", db=db, project=project),
             "inlets": dbt("run", "--select", "+orders", "--exclude", "orders", db=db, project=project)}
        c = duckdb.connect(db)
        c.execute("create table held_orders as select * from raw_orders")
        c.execute("delete from raw_orders")
        c.close()
        r["first_run_empty_source"] = dbt("run", "--select", "orders", db=db, project=project)
        c = duckdb.connect(db)
        r["rows_after_first_run"] = c.sql("select count(*) from orders").fetchall()[0][0]
        c.execute("insert into raw_orders select * from held_orders")
        r["source_orders_after_arrival"] = c.sql("select count(*) from raw_orders").fetchall()[0][0]
        c.close()
        r["second_run"] = dbt("build", "--select", "orders", db=db, project=project)
        c = duckdb.connect(db)
        r["rows_after_second_run"] = c.sql("select count(*) from orders").fetchall()[0][0]
        r["watermark_after_second_run"] = str(c.sql("select max(ordered_at) from orders").fetchall()[0][0])
        c.close()
        res[name] = r
        print(name, r["rows_after_first_run"], r["rows_after_second_run"], r["second_run"]["summary"], flush=True)
    return res


PARTS = {"unit": part_unit, "diff": part_diff, "property": part_property, "empty_start": part_empty_start}


def main():
    only = sys.argv[1:] or list(PARTS)
    os.makedirs(OUT, exist_ok=True)
    path = os.path.join(OUT, "results.json")
    results = json.load(open(path)) if os.path.exists(path) else {}
    for part in only:
        results[part] = PARTS[part]()
        json.dump(results, open(path, "w"), indent=2, default=str)


if __name__ == "__main__":
    sys.exit(main())
