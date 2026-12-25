"""Experiment 06: an ingestion-timestamp filter (Phase 7).

The usual fix for late orders (F1, F5) is to pick up new rows by when they were
*loaded*, not when they were *ordered*. This experiment gives raw_orders a
`loaded_at` column, carries it through inlet_orders, and changes the incremental
filter (in a copy of the project; orders.sql is never modified) to

    where loaded_at >= (select max(loaded_at) from {{ this }})

The Phase 4 theorem `run_correct_iff` holds for any filter, so it predicts the
result before anything runs: a run equals a full refresh if and only if every new
or changed source row has loaded_at >= the target's max(loaded_at). The fix is
therefore exactly as good as the loader's timestamps. Three loader behaviours:

  monotonic    each row is stamped when it is extracted and committed in the same
               load; a correction is restamped when it is reloaded
  unstamped    as monotonic, but a correction updates the row in place and keeps
               its old loaded_at (an in-place update or merge that does not touch
               the audit column)
  straggler    as monotonic, but about 15% of rows are committed one load late
               while keeping their extraction time (a slow or retried parallel
               job, replica lag)

Each history is also run through the Lean reference (`conform`, the same incRun
the theorems are about) with t := loaded_at and lookback 0, so dbt and the model
are compared row by row on (order id, loaded_at, order_total in cents).

Run from transform/ (needs `lake build conform` in research/lean):
  python ../research/experiments/06_ingestion_timestamp/run.py
Settings: EXP06_TRIALS (default 20), EXP06_LOADERS (comma-separated subset).
"""

import datetime as dt, json, os, random, shutil, subprocess, time
import duckdb

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "output")
EVID = os.path.join(HERE, "evidence")
PROJECT = os.getcwd()  # transform/
CONFORM = os.path.abspath(os.path.join(HERE, "..", "..", "lean", ".lake", "build", "bin", "conform"))
LOG = os.path.join(OUT, "logs.txt")
TRIALS = int(os.environ.get("EXP06_TRIALS", "20"))
LOADERS = ["monotonic", "unstamped", "straggler"]
if os.environ.get("EXP06_LOADERS"):
    LOADERS = os.environ["EXP06_LOADERS"].split(",")

ORIGINAL_FILTER = "where ordered_at >= (select max(ordered_at) from {{ this }})"
INGEST_FILTER = "where loaded_at >= (select max(loaded_at) from {{ this }})"
INLET_ANCHOR = "cast(ordered_at as {{ dbt.type_timestamp() }}) as ordered_at"

STORE = "74d66a05-2e08-41d6-b743-e5fe5ba754b4"
CUSTOMER = "bdf28d91-60ca-4e33-999d-2dee6c9a530f"
CUTOFF_DAYS = [8, 16, 24, 31]  # load b commits what was extracted by 2017-09-<cutoff>
ORDERS_PER_TRIAL = 12
STRAGGLER_RATE = 0.15


def log(text):
    with open(LOG, "a") as f:
        f.write(text)


def replace_once(path, old, new):
    s = open(path).read()
    assert s.count(old) == 1, f"anchor not found exactly once in {path}"
    open(path, "w").write(s.replace(old, new))


def make_project():
    dst = os.path.join(OUT, "project")
    shutil.rmtree(dst, ignore_errors=True)
    shutil.copytree(PROJECT, dst, ignore=shutil.ignore_patterns("target", "logs", "*.duckdb"))
    replace_once(os.path.join(dst, "models", "L1_inlets", "inlet_orders.sql"), INLET_ANCHOR,
                 INLET_ANCHOR + ",\n        cast(loaded_at as {{ dbt.type_timestamp() }}) as loaded_at")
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
    log(f"\n$ GB_DB={os.path.basename(db)} dbt {' '.join(args)} ({round(time.time() - t0, 2)}s) success={r.success}\n")
    return r.success


def make_template(project):
    db = os.path.join(OUT, "template.duckdb")
    if os.path.exists(db):
        os.remove(db)
    assert dbt("seed", db=db, project=project)
    c = duckdb.connect(db)
    c.execute("alter table raw_orders add column loaded_at timestamp")
    c.close()
    assert dbt("run", "--select", "+orders", "--exclude", "orders", db=db, project=project)
    c = duckdb.connect(db)
    c.execute("delete from raw_items")
    c.execute("delete from raw_orders")
    products = c.execute("select sku, price from raw_products order by sku").fetchall()
    c.close()
    return db, products


# ------------------------------------------------------------------ inputs
def stamp(day):
    """Day number as used for arrivals (1.5 = 2017-09-01 12:00) to a timestamp."""
    t = dt.datetime(2017, 9, 1) + dt.timedelta(seconds=round((day - 1) * 86400))
    return t.strftime("%Y-%m-%d %H:%M:%S")


def order(oid, ts, arrival, sub, sku, straggler=False):
    return {"id": oid, "ts": ts, "arrival": arrival, "sub": sub, "items": [sku], "straggler": straggler}


def gen_trial(seed, products):
    rng, srng = random.Random(seed), random.Random(seed + 100000)
    orders, corrections = [], []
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
    return orders, corrections


def edge_cases(products):
    sku, price = products[0]
    return {
        # F8: nothing has been loaded before the first run.
        "edge_empty_first_batch": (
            [order("a", "2017-09-09 10:00:00", 9, price, sku),
             order("b", "2017-09-18 10:00:00", 18, price, sku)], []),
        # The F1 order: placed on the 2nd, loaded on the 17th, after newer orders.
        "edge_late_order": (
            [order("a", "2017-09-02 12:00:00", 2.5, price, sku),
             order("b", "2017-09-10 12:00:00", 10.5, price, sku),
             order("c", "2017-09-02 13:00:00", 17.5, price, sku)], []),
        # Corrections reloaded after the watermark moved.
        "edge_corrections": (
            [order("a", "2017-09-03 12:00:00", 3.5, price, sku),
             order("b", "2017-09-11 12:00:00", 11.5, price, sku)],
            [{"id": "a", "arrival": 20, "sub": price + 500},
             {"id": "b", "arrival": 20, "sub": price + 700}]),
        # Order a is extracted on the 5th but committed a load late, after order z
        # (extracted on the 6th) set the watermark.
        "edge_straggler": (
            [order("z", "2017-09-06 08:00:00", 6.5, price, sku),
             order("a", "2017-09-05 10:00:00", 5.5, price, sku, straggler=True)], []),
    }


def batch_of(arrival):
    for b, cut in enumerate(CUTOFF_DAYS):
        if arrival < cut:
            return b
    return None


def deliver(db, loader, orders, corrections, b):
    c = duckdb.connect(db)
    for o in orders:
        ob = batch_of(o["arrival"])
        if ob is not None and loader == "straggler" and o["straggler"]:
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
            if loader == "unstamped":
                c.execute("update raw_orders set subtotal = ?, tax_paid = ?, order_total = ? where id = ?",
                          [x["sub"], tax, x["sub"] + tax, x["id"]])
            else:
                c.execute("update raw_orders set subtotal = ?, tax_paid = ?, order_total = ?, loaded_at = ? where id = ?",
                          [x["sub"], tax, x["sub"] + tax, stamp(x["arrival"]), x["id"]])
    c.close()


# ------------------------------------------------------------------ one history
def rows(db, sql):
    c = duckdb.connect(db, read_only=True)
    r = c.execute(sql).fetchall()
    c.close()
    return r


SRC_SQL = "select id, epoch(loaded_at)::bigint, order_total::bigint from raw_orders"
DBT_SQL = "select order_id, epoch(loaded_at)::bigint, round(order_total::double * 100)::bigint from orders"


def run_history(name, loader, project, template, orders, corrections):
    db = os.path.join(OUT, f"{name}.duckdb")
    shutil.copy(template, db)
    snaps, dbt_tables, ok = [], [], []
    t0 = time.time()
    for b in range(len(CUTOFF_DAYS)):
        deliver(db, loader, orders, corrections, b)
        snaps.append(rows(db, SRC_SQL))
        ok.append(dbt("run", "--select", "orders", db=db, project=project))
        dbt_tables.append(rows(db, DBT_SQL))
    dbt_seconds = time.time() - t0
    assert all(ok), f"dbt failed: {name} {ok}"

    ids = sorted({r[0] for s in snaps for r in s})
    num = {i: n for n, i in enumerate(ids)}
    lean_in = os.path.join(OUT, f"{name}.lean.txt")
    with open(lean_in, "w") as f:
        f.write("0\n")
        for s in snaps:
            f.write("S\n" + "".join(f"{num[i]} {t} {a}\n" for i, t, a in s))
    p = subprocess.run([CONFORM, lean_in], capture_output=True, text=True)
    assert p.returncode == 0, p.stderr
    lean_tables, cur = [], None
    for ln in p.stdout.splitlines():
        if ln.startswith("R "):
            cur = set()
            lean_tables.append(cur)
        else:
            i, t, a = ln.split()
            cur.add((ids[int(i)], int(t), int(a)))

    runs = []
    for k, (d, l, s) in enumerate(zip(dbt_tables, lean_tables, snaps)):
        d = set(d)
        runs.append({"run": k, "source_rows": len(s), "dbt_rows": len(d), "lean_rows": len(l),
                     "agree": d == l, "dbt_only": sorted(d - l), "lean_only": sorted(l - d),
                     "equals_full_refresh": d == set(s)})
    final, src = set(dbt_tables[-1]), set(snaps[-1])
    os.remove(db)
    return {"agree": all(r["agree"] for r in runs),
            "incremental_equals_full_refresh_at_end": final == src,
            "orders_missing_at_end": len({r[0] for r in src} - {r[0] for r in final}),
            "stale_rows_at_end": len({r[0] for r in src} & {r[0] for r in final} - {r[0] for r in final & src}),
            "revenue_short_cents": sum(r[2] for r in src) - sum(r[2] for r in final),
            "dbt_seconds": round(dbt_seconds, 1), "runs": runs}


def main():
    os.makedirs(OUT, exist_ok=True)
    os.makedirs(EVID, exist_ok=True)
    open(LOG, "w").close()
    assert os.path.exists(CONFORM), "build the Lean reference first: cd research/lean && lake build conform"
    project = make_project()
    template, products = make_template(project)
    cases = dict(edge_cases(products))
    for t in range(TRIALS):
        cases[f"random_seed{2000 + t}"] = gen_trial(2000 + t, products)
    path = os.path.join(EVID, "results.json")
    results = json.load(open(path)) if os.path.exists(path) else {}
    results.update({"filter": INGEST_FILTER, "trials": TRIALS, "seeds": [2000, 2000 + TRIALS - 1],
                    "straggler_rate": STRAGGLER_RATE})
    results.setdefault("loaders", {})
    for loader in LOADERS:
        res = results["loaders"].get(loader, {})
        for cname, (ords, corr) in cases.items():
            if cname in res:
                continue  # resumable: the sandbox pauses on long runs
            r = run_history(f"{loader}_{cname}", loader, project, template, ords, corr)
            res[cname] = r
            print(loader, cname, "AGREE" if r["agree"] else "DISAGREE",
                  "full-refresh-equal" if r["incremental_equals_full_refresh_at_end"] else
                  f"DIFFERS missing={r['orders_missing_at_end']} stale={r['stale_rows_at_end']} short={r['revenue_short_cents']}",
                  r["dbt_seconds"], flush=True)
            results["loaders"][loader] = res
            json.dump(results, open(path, "w"), indent=1)
    summary = {}
    for loader, res in results["loaders"].items():
        rnd = {k: v for k, v in res.items() if k.startswith("random")}
        summary[loader] = {
            "histories": len(res),
            "runs_compared": sum(len(r["runs"]) for r in res.values()),
            "runs_agreeing": sum(x["agree"] for r in res.values() for x in r["runs"]),
            "random_differing_from_full_refresh": sum(not r["incremental_equals_full_refresh_at_end"] for r in rnd.values()),
            "random_orders_missing": sum(r["orders_missing_at_end"] for r in rnd.values()),
            "random_stale_rows": sum(r["stale_rows_at_end"] for r in rnd.values()),
            "random_revenue_short_cents": sum(r["revenue_short_cents"] for r in rnd.values()),
            "edge": {k: ("equal" if v["incremental_equals_full_refresh_at_end"] else
                         f"differs (missing {v['orders_missing_at_end']}, stale {v['stale_rows_at_end']}, short {v['revenue_short_cents']} cents)")
                     for k, v in res.items() if k.startswith("edge")},
            "dbt_seconds": round(sum(r["dbt_seconds"] for r in res.values()), 1),
        }
    results["summary"] = summary
    json.dump(results, open(path, "w"), indent=1)
    print(json.dumps(summary, indent=1))


if __name__ == "__main__":
    main()
