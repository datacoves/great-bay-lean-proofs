"""Experiment 05: conformance of dbt with the Lean model (Phase 5).

Generated order histories are run through the real dbt model on DuckDB, batch by
batch, and through the Lean reference (`research/lean`, executable `conform`),
which runs the same `incRun` definition the Phase 4 theorems are about. After every
run the two tables are compared row by row (order id, ordered_at in epoch seconds,
order_total in cents).

Agreement is evidence that the Lean model describes dbt on these inputs. It is
tested, not proved. A disagreement means the model or one of its stated
assumptions is wrong.

Scenarios (each on its own copy of the dbt project; orders.sql is never modified):
  original   the repository's filter (lookback 0)
  lookback   3-day lookback (259,200 seconds)
Inputs per scenario:
  random     TRIALS generated histories (seeds 2000..), 4 batches, late arrivals
             and corrections, like Experiment 04
  edge       hand-written cases random data rarely hits: empty first batch,
             orders exactly at and 1 second past the 3-day boundary, corrections
             inside and outside the lookback

Run from transform/ (needs `lake build conform` in research/lean):
  python ../research/experiments/05_conformance/run.py

Settings (environment), used by the research CI workflow:
  EXP05_TRIALS     random histories per scenario (default 20)
  EXP05_SCENARIOS  comma-separated subset of: original,lookback (default both)
  EXP05_EVIDENCE   where results.json is written (default evidence/)
  EXP05_MUTATE     inject a fault into the dbt copy, to show the check fails:
                   "gt" turns the filter's >= into > (dbt then drops an order
                   exactly on the lookback boundary; the Lean model keeps it)
"""

import json, os, random, re, shutil, subprocess, sys, time
import duckdb

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "output")
EVID = os.environ.get("EXP05_EVIDENCE") or os.path.join(HERE, "evidence")
PROJECT = os.getcwd()  # transform/
CONFORM = os.path.abspath(os.path.join(HERE, "..", "..", "lean", ".lake", "build", "bin", "conform"))
LOG = os.path.join(OUT, "logs.txt")
TRIALS = int(os.environ.get("EXP05_TRIALS", "20"))
MUTATE = os.environ.get("EXP05_MUTATE", "")

ORIGINAL_FILTER = "where ordered_at >= (select max(ordered_at) from {{ this }})"
LOOKBACK_FILTER = "where ordered_at >= (select max(ordered_at) - interval 3 day from {{ this }})"
SCENARIOS = {"original": (ORIGINAL_FILTER, 0), "lookback": (LOOKBACK_FILTER, 3 * 86400)}
if os.environ.get("EXP05_SCENARIOS"):
    SCENARIOS = {k: SCENARIOS[k] for k in os.environ["EXP05_SCENARIOS"].split(",")}

STORE = "74d66a05-2e08-41d6-b743-e5fe5ba754b4"
CUSTOMER = "bdf28d91-60ca-4e33-999d-2dee6c9a530f"
CUTOFF_DAYS = [8, 16, 24, 31]  # batch b delivers what has arrived by 2017-09-<cutoff>
ORDERS_PER_TRIAL = 12


def log(text):
    with open(LOG, "a") as f:
        f.write(text)


def make_project(name, filt):
    dst = os.path.join(OUT, name, "project")
    shutil.rmtree(os.path.join(OUT, name), ignore_errors=True)
    shutil.copytree(PROJECT, dst, ignore=shutil.ignore_patterns("target", "logs", "*.duckdb"))
    path = os.path.join(dst, "models", "L2_bays", "orders.sql")
    sql = open(path).read()
    assert ORIGINAL_FILTER in sql, "orders.sql no longer matches the baseline"
    sql = sql.replace(ORIGINAL_FILTER, filt)
    if MUTATE == "gt":
        assert sql.count("ordered_at >= (select max(") == 1
        sql = sql.replace("ordered_at >= (select max(", "ordered_at > (select max(")
    elif MUTATE:
        raise SystemExit(f"unknown EXP05_MUTATE: {MUTATE}")
    open(path, "w").write(sql)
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
    log(f"\n$ [{os.path.basename(os.path.dirname(project))}] GB_DB={os.path.basename(db)} dbt {' '.join(args)} ({round(time.time() - t0, 2)}s) success={r.success}\n")
    return r.success


def make_template(project):
    db = os.path.join(OUT, "template.duckdb")
    assert dbt("seed", db=db, project=project)
    assert dbt("run", "--select", "+orders", "--exclude", "orders", db=db, project=project)
    c = duckdb.connect(db)
    c.execute("delete from raw_items")
    c.execute("delete from raw_orders")
    products = c.execute("select sku, price from raw_products order by sku").fetchall()
    c.close()
    return db, products


# ------------------------------------------------------------------ inputs
def order(oid, ts, arrival, sub, sku):
    tax = round(sub * 0.06)
    return {"id": oid, "ts": ts, "arrival": arrival, "sub": sub, "tax": tax, "items": [sku]}


def gen_trial(rng, products):
    orders, corrections = [], []
    for i in range(ORDERS_PER_TRIAL):
        day = rng.uniform(1, 30)
        ts = f"2017-09-{int(day):02d} {int((day % 1) * 24):02d}:{rng.randint(0, 59):02d}:{rng.randint(0, 59):02d}"
        late = rng.random() < 0.3
        arrival = day + (rng.uniform(1, 15) if late else 0)
        items = [rng.choice(products) for _ in range(rng.randint(1, 3))]
        sub = sum(p for _, p in items)
        o = order(f"o{i}", ts, arrival, sub, items[0][0])
        o["items"] = [s for s, _ in items]
        orders.append(o)
        if rng.random() < 0.2:
            corrections.append({"id": o["id"], "arrival": arrival + rng.uniform(1, 20), "sub": sub + 500})
    return orders, corrections


def edge_cases(products):
    sku, price = products[0]
    return {
        # F8: nothing arrives before the first run.
        "edge_empty_first_batch": (
            [order("a", "2017-09-09 10:00:00", 9, price, sku),
             order("b", "2017-09-18 10:00:00", 18, price, sku)], []),
        # Watermark 2017-09-10 00:00:00 after run 1; then one order exactly 3 days
        # earlier and one 1 second further back arrive late.
        "edge_lookback_boundary": (
            [order("a", "2017-09-02 12:00:00", 2, price, sku),
             order("b", "2017-09-10 00:00:00", 10, price, sku),
             order("c", "2017-09-07 00:00:00", 17, price, sku),
             order("d", "2017-09-06 23:59:59", 17, price, sku)], []),
        # Corrections after the watermark moved: one 1 day behind it, one 9 days.
        "edge_corrections": (
            [order("a", "2017-09-03 12:00:00", 3, price, sku),
             order("b", "2017-09-11 12:00:00", 11, price, sku),
             order("c", "2017-09-12 12:00:00", 12, price, sku)],
            [{"id": "a", "arrival": 20, "sub": price + 500},
             {"id": "b", "arrival": 20, "sub": price + 700}]),
    }


def batch_of(arrival):
    for b, cut in enumerate(CUTOFF_DAYS):
        if arrival < cut:
            return b
    return None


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
            tax = round(x["sub"] * 0.06)
            c.execute("update raw_orders set subtotal = ?, tax_paid = ?, order_total = ? where id = ?",
                      [x["sub"], tax, x["sub"] + tax, x["id"]])
    c.close()


# ------------------------------------------------------------------ one history
def rows(db, sql):
    c = duckdb.connect(db, read_only=True)
    r = c.execute(sql).fetchall()
    c.close()
    return r


SRC_SQL = "select id, epoch(ordered_at)::bigint, order_total::bigint from raw_orders"
DBT_SQL = "select order_id, epoch(ordered_at)::bigint, round(order_total::double * 100)::bigint from orders"


def run_history(name, project, L, template, orders, corrections):
    db = os.path.join(OUT, f"{name}.duckdb")
    shutil.copy(template, db)
    snaps, dbt_tables, ok = [], [], []
    t0 = time.time()
    for b in range(len(CUTOFF_DAYS)):
        deliver(db, orders, corrections, b)
        snaps.append(rows(db, SRC_SQL))
        ok.append(dbt("run", "--select", "orders", db=db, project=project))
        dbt_tables.append(rows(db, DBT_SQL))
    dbt_seconds = time.time() - t0
    assert all(ok), f"dbt failed: {name} {ok}"

    ids = sorted({r[0] for s in snaps for r in s})
    num = {i: n for n, i in enumerate(ids)}
    lean_in = os.path.join(OUT, f"{name}.lean.txt")
    with open(lean_in, "w") as f:
        f.write(f"{L}\n")
        for s in snaps:
            f.write("S\n" + "".join(f"{num[i]} {t} {a}\n" for i, t, a in s))
    t1 = time.time()
    p = subprocess.run([CONFORM, lean_in], capture_output=True, text=True)
    lean_seconds = time.time() - t1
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
    os.remove(db)
    return {"agree": all(r["agree"] for r in runs),
            "incremental_equals_full_refresh_at_end": runs[-1]["equals_full_refresh"],
            "dbt_seconds": round(dbt_seconds, 1), "lean_seconds": round(lean_seconds, 3),
            "runs": runs}


def main():
    os.makedirs(OUT, exist_ok=True)
    os.makedirs(EVID, exist_ok=True)
    open(LOG, "w").close()
    assert os.path.exists(CONFORM), "build the Lean reference first: cd research/lean && lake build conform"
    results = {"mutation": MUTATE or None, "trials_per_scenario": TRIALS, "seeds": [2000, 2000 + TRIALS - 1], "scenarios": {}}
    template = None
    for scen, (filt, L) in SCENARIOS.items():
        project = make_project(scen, filt)
        if template is None:
            template, products = make_template(project)
        cases = dict(edge_cases(products))
        for t in range(TRIALS):
            cases[f"random_seed{2000 + t}"] = gen_trial(random.Random(2000 + t), products)
        res = {}
        for cname, (ords, corr) in cases.items():
            r = run_history(f"{scen}_{cname}", project, L, template, ords, corr)
            res[cname] = r
            print(scen, cname, "AGREE" if r["agree"] else "DISAGREE",
                  "full-refresh-equal" if r["incremental_equals_full_refresh_at_end"] else "differs-from-full-refresh",
                  r["dbt_seconds"], flush=True)
            json.dump(results | {"scenarios": results["scenarios"] | {scen: res}},
                      open(os.path.join(EVID, "results.json"), "w"), indent=1)
        results["scenarios"][scen] = res
    summary = {}
    for scen, res in results["scenarios"].items():
        summary[scen] = {
            "histories": len(res),
            "runs_compared": sum(len(r["runs"]) for r in res.values()),
            "runs_agreeing": sum(x["agree"] for r in res.values() for x in r["runs"]),
            "histories_differing_from_full_refresh": sum(not r["incremental_equals_full_refresh_at_end"] for r in res.values()),
            "dbt_seconds": round(sum(r["dbt_seconds"] for r in res.values()), 1),
            "lean_seconds": round(sum(r["lean_seconds"] for r in res.values()), 3),
        }
    results["summary"] = summary
    json.dump(results, open(os.path.join(EVID, "results.json"), "w"), indent=1)
    print(json.dumps(summary, indent=1))


if __name__ == "__main__":
    main()
