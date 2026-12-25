"""Experiment 07: deleted orders and duplicate orders (Phase 7).

The F9 proofs assume one row per order (assumption 1) and no deletions
(assumption 2). This experiment breaks each assumption on purpose and records what
dbt does, what the Lean model does, and which tests notice.

  deletes     about 20% of orders are hard-deleted from raw_orders some days
              after they were loaded (a cancelled order purged upstream)
  duplicates  about 15% of orders are delivered a second time, as an exact copy
              of the raw_orders row, some days later (at-least-once delivery)

Both use the repository's filter (no lookback), on a copy of the project with the
two reconciliation tests from Experiments 02 and 03 added. After the last load of
each history, `dbt test` runs on `inlet_orders` and `orders`, so the results show
which existing and added tests fail.

Each history also runs through the Lean reference (`conform`), and the tables are
compared row by row as multisets (duplicates count).

Run from transform/ (needs `lake build conform` in research/lean):
  python ../research/experiments/07_deletes_duplicates/run.py
Settings: EXP07_TRIALS (default 20), EXP07_SCENARIOS (comma-separated subset).
The script resumes from evidence/results.json; delete it to start over.
"""

import json, os, random, re, shutil, subprocess, time
from collections import Counter
import duckdb

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "output")
EVID = os.path.join(HERE, "evidence")
PROJECT = os.getcwd()  # transform/
CONFORM = os.path.abspath(os.path.join(HERE, "..", "..", "lean", ".lake", "build", "bin", "conform"))
LOG = os.path.join(OUT, "logs.txt")
TRIALS = int(os.environ.get("EXP07_TRIALS", "20"))
SCENARIOS = ["deletes", "duplicates"]
if os.environ.get("EXP07_SCENARIOS"):
    SCENARIOS = os.environ["EXP07_SCENARIOS"].split(",")

# The two reconciliation tests, as written in Experiments 02 and 03.
RECON_TEST = """-- Source-to-target reconciliation: every source order must reach `orders`.
select s.order_id, s.ordered_at
from {{ ref('inlet_orders') }} s
left join {{ ref('orders') }} t on s.order_id = t.order_id
where t.order_id is null
"""
VALUE_TEST = """-- Source-to-target value reconciliation: each order's amounts must match.
select s.order_id, s.order_total as source_total, t.order_total as target_total
from {{ ref('inlet_orders') }} s
join {{ ref('orders') }} t on s.order_id = t.order_id
where s.order_total is distinct from t.order_total
   or s.tax_paid is distinct from t.tax_paid
"""

STORE = "74d66a05-2e08-41d6-b743-e5fe5ba754b4"
CUSTOMER = "bdf28d91-60ca-4e33-999d-2dee6c9a530f"
CUTOFF_DAYS = [8, 16, 24, 31]
ORDERS_PER_TRIAL = 12
DELETE_RATE, DUP_RATE = 0.2, 0.15


def log(text):
    with open(LOG, "a") as f:
        f.write(text)


def make_project():
    dst = os.path.join(OUT, "project")
    shutil.rmtree(dst, ignore_errors=True)
    shutil.copytree(PROJECT, dst, ignore=shutil.ignore_patterns("target", "logs", "*.duckdb"))
    os.makedirs(os.path.join(dst, "tests"), exist_ok=True)
    open(os.path.join(dst, "tests", "reconcile_orders_to_source.sql"), "w").write(RECON_TEST)
    open(os.path.join(dst, "tests", "reconcile_order_amounts_to_source.sql"), "w").write(VALUE_TEST)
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
    return r


def make_template(project):
    db = os.path.join(OUT, "template.duckdb")
    if os.path.exists(db):
        os.remove(db)
    assert dbt("seed", db=db, project=project).success
    # inlet_customers too: a relationships test on orders reads it.
    assert dbt("run", "--select", "+orders", "inlet_customers", "--exclude", "orders", db=db, project=project).success
    c = duckdb.connect(db)
    c.execute("delete from raw_items")
    c.execute("delete from raw_orders")
    products = c.execute("select sku, price from raw_products order by sku").fetchall()
    c.close()
    return db, products


# ------------------------------------------------------------------ inputs
def order(oid, ts, arrival, sub, sku):
    return {"id": oid, "ts": ts, "arrival": arrival, "sub": sub, "items": [sku]}


def gen_trial(seed, products, scenario):
    """Same orders as Experiments 05 and 06 (corrections included); a separate
    random stream picks the deletions or duplicates, so both scenarios share orders."""
    rng, xrng = random.Random(seed), random.Random(seed + 200000)
    orders, corrections, events = [], [], []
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
        roll, later = xrng.random(), arrival + xrng.uniform(1, 15)
        if scenario == "deletes" and roll < DELETE_RATE:
            events.append({"kind": "delete", "id": o["id"], "arrival": later})
        if scenario == "duplicates" and roll < DUP_RATE:
            events.append({"kind": "dup", "id": o["id"], "arrival": later})
    return orders, corrections, events


def edge_cases(products, scenario):
    sku, price = products[0]
    a = order("a", "2017-09-02 12:00:00", 2.5, price, sku)
    b = order("b", "2017-09-10 12:00:00", 10.5, price, sku)
    if scenario == "deletes":
        return {
            # An old order is purged upstream after it was loaded.
            "edge_delete_old": ([a, b], [], [{"kind": "delete", "id": "a", "arrival": 17}]),
            # The newest order is purged; it keeps holding the watermark, so a late
            # order older than it but newer than everything left is dropped.
            "edge_delete_newest": ([a, b, order("c", "2017-09-09 12:00:00", 20, price, sku)], [],
                                   [{"kind": "delete", "id": "b", "arrival": 17}]),
        }
    return {
        # Delivered twice in the same load: both paths keep both copies.
        "edge_dup_same_load": ([a, b], [], [{"kind": "dup", "id": "a", "arrival": 3}]),
        # An old order delivered again later: incremental keeps one copy, a full
        # refresh two.
        "edge_dup_later": ([a, b], [], [{"kind": "dup", "id": "a", "arrival": 17}]),
    }


def batch_of(arrival):
    for b, cut in enumerate(CUTOFF_DAYS):
        if arrival < cut:
            return b
    return None


def deliver(db, orders, corrections, events, b):
    c = duckdb.connect(db)
    by_id = {o["id"]: o for o in orders}
    for o in orders:
        if batch_of(o["arrival"]) == b:
            tax = round(o["sub"] * 0.06)
            c.execute("insert into raw_orders values (?, ?, ?, ?, ?, ?, ?)",
                      [o["id"], CUSTOMER, o["ts"], STORE, o["sub"], tax, o["sub"] + tax])
            for k, sku in enumerate(o["items"]):
                c.execute("insert into raw_items values (?, ?, ?)", [f"{o['id']}-i{k}", o["id"], sku])
    for x in corrections:
        if batch_of(x["arrival"]) == b:
            tax = round(x["sub"] * 0.06)
            c.execute("update raw_orders set subtotal = ?, tax_paid = ?, order_total = ? where id = ?",
                      [x["sub"], tax, x["sub"] + tax, x["id"]])
    for e in events:
        if batch_of(e["arrival"]) != b:
            continue
        if e["kind"] == "delete":
            c.execute("delete from raw_items where order_id = ?", [e["id"]])
            c.execute("delete from raw_orders where id = ?", [e["id"]])
        else:
            # Copy of the row as it is now (after any correction); skipped if the
            # order has not arrived yet.
            c.execute("insert into raw_orders select * from raw_orders where id = ? limit 1", [e["id"]])
    c.close()


# ------------------------------------------------------------------ one history
def rows(db, sql):
    c = duckdb.connect(db, read_only=True)
    r = c.execute(sql).fetchall()
    c.close()
    return r


SRC_SQL = "select id, epoch(ordered_at)::bigint, order_total::bigint from raw_orders"
DBT_SQL = "select order_id, epoch(ordered_at)::bigint, round(order_total::double * 100)::bigint from orders"


def test_results(db, project):
    r = dbt("test", "--select", "inlet_orders", "orders", db=db, project=project)
    out = {}
    for res in r.result.results if r.result else []:
        out[res.node.name] = str(res.status)
    return out


def run_history(name, project, template, orders, corrections, events):
    db = os.path.join(OUT, f"{name}.duckdb")
    shutil.copy(template, db)
    snaps, dbt_tables, ok = [], [], []
    t0 = time.time()
    for b in range(len(CUTOFF_DAYS)):
        deliver(db, orders, corrections, events, b)
        snaps.append(rows(db, SRC_SQL))
        ok.append(dbt("run", "--select", "orders", db=db, project=project).success)
        dbt_tables.append(rows(db, DBT_SQL))
    dbt_seconds = time.time() - t0
    tests = test_results(db, project)
    os.remove(db)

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
            cur = Counter()
            lean_tables.append(cur)
        else:
            i, t, a = ln.split()
            cur[(ids[int(i)], int(t), int(a))] += 1

    runs = []
    for k, (d, l, s) in enumerate(zip(dbt_tables, lean_tables, snaps)):
        d, s = Counter(d), Counter(s)
        runs.append({"run": k, "dbt_ok": ok[k], "source_rows": sum(s.values()), "dbt_rows": sum(d.values()),
                     "lean_rows": sum(l.values()), "agree": d == l,
                     "dbt_only": sorted((d - l).elements()), "lean_only": sorted((l - d).elements()),
                     "equals_full_refresh": d == s})
    final, src = Counter(dbt_tables[-1]), Counter(snaps[-1])
    src_ids, fin_ids = {r[0] for r in src}, {r[0] for r in final}
    return {"agree": all(r["agree"] for r in runs),
            "first_run_empty": runs[0]["source_rows"] == 0,
            "incremental_equals_full_refresh_at_end": final == src,
            "orders_missing_at_end": len(src_ids - fin_ids),
            "deleted_orders_kept_at_end": len(fin_ids - src_ids),
            "deleted_orders_kept_cents": sum(r[2] * n for r, n in final.items() if r[0] not in src_ids),
            "duplicate_rows_source": sum(src.values()) - len(src_ids),
            "duplicate_rows_target": sum(final.values()) - len(fin_ids),
            "revenue_target_minus_source_cents": sum(r[2] * n for r, n in final.items()) - sum(r[2] * n for r, n in src.items()),
            "tests": tests, "dbt_seconds": round(dbt_seconds, 1), "runs": runs}


def main():
    os.makedirs(OUT, exist_ok=True)
    os.makedirs(EVID, exist_ok=True)
    open(LOG, "w").close()
    assert os.path.exists(CONFORM), "build the Lean reference first: cd research/lean && lake build conform"
    project = make_project()
    template, products = make_template(project)
    path = os.path.join(EVID, "results.json")
    results = json.load(open(path)) if os.path.exists(path) else {}
    results.update({"filter": "original (no lookback)", "trials": TRIALS, "seeds": [2000, 2000 + TRIALS - 1],
                    "delete_rate": DELETE_RATE, "duplicate_rate": DUP_RATE})
    results.setdefault("scenarios", {})
    for scen in SCENARIOS:
        cases = dict(edge_cases(products, scen))
        for t in range(TRIALS):
            cases[f"random_seed{2000 + t}"] = gen_trial(2000 + t, products, scen)
        res = results["scenarios"].get(scen, {})
        for cname, (ords, corr, ev) in cases.items():
            if cname in res:
                continue
            r = run_history(f"{scen}_{cname}", project, template, ords, corr, ev)
            res[cname] = r
            failing = sorted(k for k, v in r["tests"].items() if v != "pass")
            print(scen, cname, "AGREE" if r["agree"] else "DISAGREE",
                  "equal" if r["incremental_equals_full_refresh_at_end"] else "DIFFERS",
                  f"kept={r['deleted_orders_kept_at_end']} dupT={r['duplicate_rows_target']} dupS={r['duplicate_rows_source']}",
                  f"rev={r['revenue_target_minus_source_cents']} fail={failing}", r["dbt_seconds"], flush=True)
            results["scenarios"][scen] = res
            json.dump(results, open(path, "w"), indent=1)
    json.dump(results, open(path, "w"), indent=1)


if __name__ == "__main__":
    main()
