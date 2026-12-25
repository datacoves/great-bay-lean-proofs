"""Experiment 08: do the cheap checks work? (Phase 8a)

Phase 8 grades an AI's recommended checks against an answer key (see the Phase 8
plan). Before that key can be used, each cheap check in it has to be shown to
catch the problem it is there for, without false alarms. The expensive check, a
full row-by-row match in both directions (the same as comparing with a full
refresh), catches every case by construction; it is the reference here.

Checks, run after every incremental run:

  monthly_totals   L2, every run. Order count and order_total in cents, by month,
                   in `orders` vs `inlet_orders`. Same SQL a dbt singular test runs.
  not_empty        L2, every run. `orders` is empty while `inlet_orders` is not (F8).
  newest_matches   L2, every run. max(ordered_at) in `orders` equals the one in
                   `inlet_orders`.
  source_shrinks   L0, every load. raw_orders has fewer rows than at the last load.
                   Needs the last count stored (an audit table).
  stamps_forward   L0, every load. A row that is new or changed since the last load
                   has loaded_at older than the newest loaded_at of the last load.
                   Needs the last load's rows (or max loaded_at and ids) stored.
  row_level        reference. `orders` differs from a full refresh of raw_orders.

Scenarios (same orders and seeds 2000-2019 as Experiments 05-07):

  late_corrections  repository filter (ordered_at watermark); ~30% of orders arrive
                    late, ~20% get a correction; loader stamps rows in order
  deletes           as late_corrections, plus ~20% of orders hard-deleted upstream
                    some days after loading (Experiment 07)
  straggler         ingestion-timestamp filter (Experiment 06); ~15% of rows are
                    committed one load late with their old loaded_at

A run is "wrong" when `orders` differs from a full refresh (row_level fails). For
each check the result counts runs wrong and caught, wrong and missed, and right
but flagged (a false alarm). A second part times each check on the full seed data
(59,199 orders), next to an incremental run and a full refresh.

Run from transform/:  python ../research/experiments/08_cheap_checks/run.py
Settings: EXP08_TRIALS (default 20), EXP08_SCENARIOS (comma-separated subset),
EXP08_PART (histories, cost, or both; default both).
The script resumes from evidence/results.json; delete it to start over.
"""

import datetime as dt, json, os, random, shutil, statistics, time
from collections import Counter
import duckdb

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "output")
EVID = os.path.join(HERE, "evidence")
PROJECT = os.getcwd()  # transform/
LOG = os.path.join(OUT, "logs.txt")
TRIALS = int(os.environ.get("EXP08_TRIALS", "20"))
SCENARIOS = ["late_corrections", "deletes", "straggler"]
if os.environ.get("EXP08_SCENARIOS"):
    SCENARIOS = os.environ["EXP08_SCENARIOS"].split(",")
PART = os.environ.get("EXP08_PART", "both")

ORIGINAL_FILTER = "where ordered_at >= (select max(ordered_at) from {{ this }})"
INGEST_FILTER = "where loaded_at >= (select max(loaded_at) from {{ this }})"
INLET_ANCHOR = "cast(ordered_at as {{ dbt.type_timestamp() }}) as ordered_at"

STORE = "74d66a05-2e08-41d6-b743-e5fe5ba754b4"
CUSTOMER = "bdf28d91-60ca-4e33-999d-2dee6c9a530f"
CUTOFF_DAYS = [8, 16, 24, 31]
ORDERS_PER_TRIAL = 12
STRAGGLER_RATE, DELETE_RATE = 0.15, 0.2

# The L2 checks, as a dbt singular test would run them (refs resolved to main.*).
# Each returns rows when the check fails.
CHECKS_SQL = {
    "monthly_totals": """
        with s as (select date_trunc('month', ordered_at) m, count(*) n,
                          sum(round(order_total * 100)) c from main.inlet_orders group by 1),
             t as (select date_trunc('month', ordered_at) m, count(*) n,
                          sum(round(order_total * 100)) c from main.orders group by 1)
        select coalesce(s.m, t.m) from s full outer join t on s.m = t.m
        where s.n is distinct from t.n or s.c is distinct from t.c""",
    "not_empty": """
        select 1 where (select count(*) from main.orders) = 0
                   and (select count(*) from main.inlet_orders) > 0""",
    "newest_matches": """
        select 1 where (select max(ordered_at) from main.orders)
                       is distinct from (select max(ordered_at) from main.inlet_orders)""",
}
ROW_LEVEL_SQL = """
    with s as (select order_id, ordered_at, round(order_total * 100) c from main.inlet_orders),
         t as (select order_id, ordered_at, round(order_total * 100) c from main.orders)
    (select * from s except all select * from t)
    union all
    (select * from t except all select * from s)"""
CHECKS = ["monthly_totals", "not_empty", "newest_matches", "source_shrinks", "stamps_forward"]


def log(text):
    with open(LOG, "a") as f:
        f.write(text)


def replace_once(path, old, new):
    s = open(path).read()
    assert s.count(old) == 1, f"anchor not found exactly once in {path}"
    open(path, "w").write(s.replace(old, new))


def make_project(name, ingest):
    dst = os.path.join(OUT, f"project_{name}")
    shutil.rmtree(dst, ignore_errors=True)
    shutil.copytree(PROJECT, dst, ignore=shutil.ignore_patterns("target", "logs", "*.duckdb"))
    replace_once(os.path.join(dst, "models", "L1_inlets", "inlet_orders.sql"), INLET_ANCHOR,
                 INLET_ANCHOR + ",\n        cast(loaded_at as {{ dbt.type_timestamp() }}) as loaded_at")
    if ingest:
        replace_once(os.path.join(dst, "models", "L2_bays", "orders.sql"), ORIGINAL_FILTER, INGEST_FILTER)
    return dst


_RUNNER = None


def dbt(*args, db, project):
    global _RUNNER
    from dbt.cli.main import dbtRunner
    from dbt.adapters.duckdb.connections import DuckDBConnectionManager
    _RUNNER = _RUNNER or dbtRunner()
    os.environ.update(GB_DB=db, DBT_SCHEMA="main", DBT_PROFILES_DIR=project)
    t0 = time.time()
    r = _RUNNER.invoke([*args, "--project-dir", project, "--quiet"])
    DuckDBConnectionManager.close_all_connections()
    secs = time.time() - t0
    log(f"\n$ GB_DB={os.path.basename(db)} dbt {' '.join(args)} ({round(secs, 2)}s) success={r.success}\n")
    return r.success, secs


def seeded_db(name, project):
    """Seeds plus loaded_at, with everything upstream of orders built."""
    db = os.path.join(OUT, f"{name}.duckdb")
    if os.path.exists(db):
        os.remove(db)
    assert dbt("seed", db=db, project=project)[0]
    c = duckdb.connect(db)
    c.execute("alter table raw_orders add column loaded_at timestamp")
    c.execute("update raw_orders set loaded_at = ordered_at")
    c.close()
    assert dbt("run", "--select", "+orders", "inlet_customers", "--exclude", "orders", db=db, project=project)[0]
    c = duckdb.connect(db, read_only=True)
    kind = c.execute("select table_type from information_schema.tables where table_name = 'inlet_orders'").fetchone()[0]
    c.close()
    assert kind == "VIEW", "inlet_orders must read raw_orders live"
    return db


def make_template(name, project):
    db = seeded_db(f"template_{name}", project)
    c = duckdb.connect(db)
    c.execute("delete from raw_items")
    c.execute("delete from raw_orders")
    products = c.execute("select sku, price from raw_products order by sku").fetchall()
    c.close()
    return db, products


# ------------------------------------------------------------------ inputs
def stamp(day):
    t = dt.datetime(2017, 9, 1) + dt.timedelta(seconds=round((day - 1) * 86400))
    return t.strftime("%Y-%m-%d %H:%M:%S")


def order(oid, ts, arrival, sub, sku, straggler=False):
    return {"id": oid, "ts": ts, "arrival": arrival, "sub": sub, "items": [sku], "straggler": straggler}


def gen_trial(seed, products, scenario):
    """Same random streams as Experiments 05-07, so the orders match theirs."""
    rng, srng, xrng = random.Random(seed), random.Random(seed + 100000), random.Random(seed + 200000)
    orders, corrections, deletes = [], [], []
    for i in range(ORDERS_PER_TRIAL):
        day = rng.uniform(1, 30)
        ts = f"2017-09-{int(day):02d} {int((day % 1) * 24):02d}:{rng.randint(0, 59):02d}:{rng.randint(0, 59):02d}"
        late = rng.random() < 0.3
        arrival = day + (rng.uniform(1, 15) if late else 0)
        items = [rng.choice(products) for _ in range(rng.randint(1, 3))]
        sub = sum(p for _, p in items)
        o = order(f"o{i}", ts, arrival, sub, items[0][0], straggler=srng.random() < STRAGGLER_RATE)
        o["items"] = [s for s, _ in items]
        orders.append(o)
        if rng.random() < 0.2:
            corrections.append({"id": o["id"], "arrival": arrival + rng.uniform(1, 20), "sub": sub + 500})
        roll, later = xrng.random(), arrival + xrng.uniform(1, 15)
        if scenario == "deletes" and roll < DELETE_RATE:
            deletes.append({"id": o["id"], "arrival": later})
    return orders, corrections, deletes


def edge_cases(products, scenario):
    sku, price = products[0]
    a = order("a", "2017-09-02 12:00:00", 2.5, price, sku)
    b = order("b", "2017-09-10 12:00:00", 10.5, price, sku)
    if scenario == "late_corrections":
        return {
            "edge_empty_first_batch": ([order("a", "2017-09-09 10:00:00", 9, price, sku),
                                        order("b", "2017-09-18 10:00:00", 18, price, sku)], [], []),
            "edge_late_order": ([a, b, order("c", "2017-09-02 13:00:00", 17.5, price, sku)], [], []),
            "edge_corrections": ([order("a", "2017-09-03 12:00:00", 3.5, price, sku),
                                  order("b", "2017-09-11 12:00:00", 11.5, price, sku)],
                                 [{"id": "a", "arrival": 20, "sub": price + 500},
                                  {"id": "b", "arrival": 20, "sub": price + 700}], []),
        }
    if scenario == "deletes":
        return {
            "edge_delete_old": ([a, b], [], [{"id": "a", "arrival": 17}]),
            # A deletion in the same load as a new order: the source count does not drop.
            "edge_delete_with_new_order": ([a, b, order("c", "2017-09-18 12:00:00", 18.5, price, sku)], [],
                                           [{"id": "a", "arrival": 17}]),
            "edge_delete_newest": ([a, b, order("c", "2017-09-09 12:00:00", 20, price, sku)], [],
                                   [{"id": "b", "arrival": 17}]),
        }
    return {
        "edge_straggler": ([order("z", "2017-09-06 08:00:00", 6.5, price, sku),
                            order("a", "2017-09-05 10:00:00", 5.5, price, sku, straggler=True)], [], []),
    }


def batch_of(arrival):
    for b, cut in enumerate(CUTOFF_DAYS):
        if arrival < cut:
            return b
    return None


def deliver(db, scenario, orders, corrections, deletes, b):
    c = duckdb.connect(db)
    for o in orders:
        ob = batch_of(o["arrival"])
        if ob is not None and scenario == "straggler" and o["straggler"]:
            ob = ob + 1 if ob + 1 < len(CUTOFF_DAYS) else None
        if ob == b:
            tax = round(o["sub"] * 0.06)
            c.execute("insert into raw_orders values (?, ?, ?, ?, ?, ?, ?, ?)",
                      [o["id"], CUSTOMER, o["ts"], STORE, o["sub"], tax, o["sub"] + tax, stamp(o["arrival"])])
            for k, sku in enumerate(o["items"]):
                c.execute("insert into raw_items values (?, ?, ?)", [f"{o['id']}-i{k}", o["id"], sku])
    for x in corrections:
        if batch_of(x["arrival"]) == b:
            tax = round(x["sub"] * 0.06)
            c.execute("update raw_orders set subtotal = ?, tax_paid = ?, order_total = ?, loaded_at = ? where id = ?",
                      [x["sub"], tax, x["sub"] + tax, stamp(x["arrival"]), x["id"]])
    for e in deletes:
        if batch_of(e["arrival"]) == b:
            c.execute("delete from raw_items where order_id = ?", [e["id"]])
            c.execute("delete from raw_orders where id = ?", [e["id"]])
    c.close()


# ------------------------------------------------------------------ one history
def query(db, sql):
    c = duckdb.connect(db, read_only=True)
    r = c.execute(sql).fetchall()
    c.close()
    return r


RAW_SQL = "select id, order_total::bigint, loaded_at from raw_orders"


def run_history(name, scenario, project, template, orders, corrections, deletes):
    db = os.path.join(OUT, f"{name}.duckdb")
    shutil.copy(template, db)
    runs, prev = [], None
    for b in range(len(CUTOFF_DAYS)):
        deliver(db, scenario, orders, corrections, deletes, b)
        raw = query(db, RAW_SQL)
        ok, _ = dbt("run", "--select", "orders", db=db, project=project)
        fails = {k: bool(query(db, sql)) for k, sql in CHECKS_SQL.items()}
        wrong_rows = query(db, ROW_LEVEL_SQL)
        if prev is None:
            fails["source_shrinks"] = False
            fails["stamps_forward"] = False
        else:
            fails["source_shrinks"] = len(raw) < len(prev)
            prev_max = max((r[2] for r in prev), default=None)
            before = set(prev)
            fresh = [r for r in raw if r not in before]
            fails["stamps_forward"] = prev_max is not None and any(r[2] < prev_max for r in fresh)
        runs.append({"run": b, "dbt_ok": ok, "source_rows": len(raw), "wrong": bool(wrong_rows),
                     "wrong_rows": len(wrong_rows), "fails": fails})
        prev = raw
    os.remove(db)
    return {"runs": runs, "wrong_at_end": runs[-1]["wrong"],
            "first_run_empty": runs[0]["source_rows"] == 0}


def tally(results):
    out = {}
    for scen, cases in results.items():
        t = {k: Counter() for k in CHECKS}
        hist = {k: Counter() for k in CHECKS}
        for case in cases.values():
            ever_wrong = any(r["wrong"] for r in case["runs"])
            for k in CHECKS:
                for r in case["runs"]:
                    f = r["fails"][k]
                    t[k]["wrong_caught" if r["wrong"] and f else "wrong_missed" if r["wrong"] else
                         "right_flagged" if f else "right_quiet"] += 1
                if ever_wrong:
                    hist[k]["histories_wrong"] += 1
                    if any(r["wrong"] and r["fails"][k] for r in case["runs"]):
                        hist[k]["histories_caught"] += 1
        any_cheap = Counter()
        for case in cases.values():
            for r in case["runs"]:
                if r["wrong"]:
                    any_cheap["wrong_runs"] += 1
                    if any(r["fails"][k] for k in CHECKS):
                        any_cheap["caught_by_some_cheap_check"] += 1
        out[scen] = {"per_run": {k: dict(v) for k, v in t.items()},
                     "per_history": {k: dict(v) for k, v in hist.items()},
                     "all_cheap_checks_together": dict(any_cheap)}
    return out


# ------------------------------------------------------------------ cost
def cost():
    project = make_project("cost", ingest=False)
    db = seeded_db("cost", project)
    _, full = dbt("run", "--select", "orders", "--full-refresh", db=db, project=project)
    _, full2 = dbt("run", "--select", "orders", "--full-refresh", db=db, project=project)
    _, inc = dbt("run", "--select", "orders", db=db, project=project)
    _, inc2 = dbt("run", "--select", "orders", db=db, project=project)
    n = query(db, "select count(*) from orders")[0][0]
    timings = {}
    c = duckdb.connect(db, read_only=True)
    for k, sql in {**CHECKS_SQL, "row_level": ROW_LEVEL_SQL}.items():
        xs = []
        for _ in range(21):
            t0 = time.perf_counter()
            c.execute(sql).fetchall()
            xs.append(time.perf_counter() - t0)
        timings[k] = round(statistics.median(xs) * 1000, 2)
    c.close()
    os.remove(db)
    return {"orders": n, "check_median_ms": timings,
            "dbt_full_refresh_s": [round(full, 2), round(full2, 2)],
            "dbt_incremental_run_s": [round(inc, 2), round(inc2, 2)],
            "note": "DuckDB on one throttled sandbox CPU; dbt timings include dbt's own start-up. "
                    "Compare checks with each other, not with a production warehouse."}


def main():
    os.makedirs(OUT, exist_ok=True)
    os.makedirs(EVID, exist_ok=True)
    open(LOG, "w").close()
    path = os.path.join(EVID, "results.json")
    results = json.load(open(path)) if os.path.exists(path) else {}
    results.update({"trials": TRIALS, "seeds": [2000, 2000 + TRIALS - 1],
                    "straggler_rate": STRAGGLER_RATE, "delete_rate": DELETE_RATE})
    results.setdefault("histories", {})
    if PART in ("histories", "both"):
        projects = {}
        for scen in SCENARIOS:
            ingest = scen == "straggler"
            key = "ingest" if ingest else "watermark"
            if key not in projects:
                p = make_project(key, ingest)
                projects[key] = (p, *make_template(key, p))
            project, template, products = projects[key]
            cases = dict(edge_cases(products, scen))
            for t in range(TRIALS):
                cases[f"random_seed{2000 + t}"] = gen_trial(2000 + t, products, scen)
            res = results["histories"].get(scen, {})
            for cname, (ords, corr, dels) in cases.items():
                if cname in res:
                    continue
                r = run_history(f"{scen}_{cname}", scen, project, template, ords, corr, dels)
                res[cname] = r
                caught = sorted({k for x in r["runs"] if x["wrong"] for k in CHECKS if x["fails"][k]})
                alarms = sorted({k for x in r["runs"] if not x["wrong"] for k in CHECKS if x["fails"][k]})
                print(scen, cname, "wrong_runs=%d" % sum(x["wrong"] for x in r["runs"]),
                      "caught_by=%s" % caught, "false_alarms=%s" % alarms, flush=True)
                results["histories"][scen] = res
                results["summary"] = tally(results["histories"])
                json.dump(results, open(path, "w"), indent=1)
    if PART in ("cost", "both") and "cost" not in results:
        results["cost"] = cost()
        print("cost", results["cost"], flush=True)
    results["summary"] = tally(results["histories"])
    json.dump(results, open(path, "w"), indent=1)


if __name__ == "__main__":
    main()
