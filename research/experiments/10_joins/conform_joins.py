"""Experiment 10, part 2: conformance of dbt with the Lean model of the joins (Phase 8c).

Generated histories run through the real dbt model on DuckDB, batch by batch, and through
the Lean reference `conformJ` (research/lean/MainJ.lean), which runs `incRunJ`, the
definition the Joins.lean theorems are about. After every run the two `orders` tables are
compared row by row on: order id, ordered_at (epoch seconds), order_total (cents), item
count, subtotal (cents, or NULL when the order has no items) and location name.
`order_cost` (supplies) is not compared: the Lean model does not include supplies.

Agreement is evidence that the Lean model describes dbt on these inputs. It is tested,
not proved.

Each history has 12 orders at 2 stores and 4 loads (cutoffs 2017-09-08, 16, 24, 31):
  * 30% of orders arrive late (1 to 15 days after ordered_at);
  * 30% of orders arrive before their items; the items follow 1 to 15 days later;
  * in each load after the first, with probability 0.3 a product price rises by 100 to
    300 cents, and with probability 0.15 a store is renamed.
Plus hand-written edge cases. Both filters: original (lookback 0) and 3-day lookback.

Run from transform/ (needs `lake build conformJ` in research/lean):
  python ../research/experiments/10_joins/conform_joins.py
Settings: EXP10_TRIALS (default 20), EXP10_SCENARIOS (original,lookback).
"""

import json, os, random, shutil, subprocess, sys, time
import duckdb

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "output", "conformance")
EVID = os.path.join(HERE, "evidence")
PROJECT = os.getcwd()
CONFORM = os.path.abspath(os.path.join(HERE, "..", "..", "lean", ".lake", "build", "bin", "conformJ"))
LOG = os.path.join(OUT, "logs.txt")
TRIALS = int(os.environ.get("EXP10_TRIALS", "20"))

ORIGINAL_FILTER = "where ordered_at >= (select max(ordered_at) from {{ this }})"
LOOKBACK_FILTER = "where ordered_at >= (select max(ordered_at) - interval 3 day from {{ this }})"
SCENARIOS = {"original": (ORIGINAL_FILTER, 0), "lookback": (LOOKBACK_FILTER, 3 * 86400)}
if os.environ.get("EXP10_SCENARIOS"):
    SCENARIOS = {k: SCENARIOS[k] for k in os.environ["EXP10_SCENARIOS"].split(",")}

CUSTOMER = "bdf28d91-60ca-4e33-999d-2dee6c9a530f"
STORES = ["74d66a05-2e08-41d6-b743-e5fe5ba754b4", "de4cda82-d821-4a4f-85f1-d88a6ea32fc2"]
CUTOFF_DAYS = [8, 16, 24, 31]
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
    assert sql.count(ORIGINAL_FILTER) == 1, "orders.sql no longer matches the baseline"
    open(path, "w").write(sql.replace(ORIGINAL_FILTER, filt))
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
    if os.path.exists(db):
        os.remove(db)
    assert dbt("seed", db=db, project=project)
    assert dbt("run", "--select", "+orders", "--exclude", "orders", db=db, project=project)
    c = duckdb.connect(db)
    c.execute("delete from raw_items")
    c.execute("delete from raw_orders")
    products = c.execute("select sku, price from raw_products order by sku").fetchall()
    c.close()
    return db, products


# ------------------------------------------------------------------ inputs
# An event is (arrival_day, kind, payload). Kinds: order, items, price, rename.
def ts_of(day):
    return f"2017-09-{int(day):02d} {int((day % 1) * 24):02d}:{int((day * 1440) % 60):02d}:00"


def gen_trial(rng, products):
    ev = []
    for i in range(ORDERS_PER_TRIAL):
        day = rng.uniform(1, 30)
        arrival = day + (rng.uniform(1, 15) if rng.random() < 0.3 else 0)
        skus = [rng.choice(products)[0] for _ in range(rng.randint(1, 3))]
        amt = rng.randint(500, 3000)
        ev.append((arrival, "order", (f"o{i}", ts_of(day), rng.choice(STORES), amt)))
        items_at = arrival + (rng.uniform(1, 15) if rng.random() < 0.3 else 0)
        ev.append((items_at, "items", (f"o{i}", skus)))
    for cut in CUTOFF_DAYS[1:]:
        if rng.random() < 0.3:
            ev.append((cut - 0.5, "price", (rng.choice(products)[0], rng.randint(100, 300))))
        if rng.random() < 0.15:
            ev.append((cut - 0.5, "rename", (rng.choice(STORES), f"Renamed {cut}")))
    return ev


def edge_cases(products):
    sku = products[0][0]
    p, b = STORES
    return {
        # Items arrive after the watermark passed the order (F19 late items).
        "edge_late_items": [
            (2, "order", ("a", "2017-09-02 12:00:00", p, 1000)),
            (5, "order", ("b", "2017-09-05 12:00:00", p, 1000)), (5, "items", ("b", [sku])),
            (12, "items", ("a", [sku, sku]))],
        # Items arrive for the order that holds the watermark: `>=` re-selects it.
        "edge_items_at_watermark": [
            (5, "order", ("a", "2017-09-05 12:00:00", p, 1000)),
            (12, "items", ("a", [sku]))],
        # Items arrive 2 days behind the watermark: the lookback catches it, the original
        # filter does not.
        "edge_items_in_lookback": [
            (3, "order", ("a", "2017-09-03 12:00:00", p, 1000)), (3, "items", ("a", [sku])),
            (5, "order", ("b", "2017-09-05 12:00:00", p, 1000)),
            (7, "order", ("c", "2017-09-07 12:00:00", p, 1000)), (7, "items", ("c", [sku])),
            (12, "items", ("b", [sku]))],
        # A price rise and a rename after orders are loaded.
        "edge_price_and_rename": [
            (2, "order", ("a", "2017-09-02 12:00:00", b, 1000)), (2, "items", ("a", [sku])),
            (5, "order", ("c", "2017-09-05 12:00:00", p, 1000)), (5, "items", ("c", [sku])),
            (12, "order", ("b", "2017-09-12 12:00:00", b, 1000)), (12, "items", ("b", [sku])),
            (12, "price", (sku, 200)), (12, "rename", (b, "Brooklyn Heights"))],
    }


def batch_of(day):
    for k, cut in enumerate(CUTOFF_DAYS):
        if day < cut:
            return k
    return None


def deliver(db, events, k):
    c = duckdb.connect(db)
    for day, kind, x in events:
        if batch_of(day) != k:
            continue
        if kind == "order":
            oid, ts, store, amt = x
            c.execute("insert into raw_orders values (?, ?, ?, ?, ?, ?, ?)",
                      [oid, CUSTOMER, ts, store, amt, 0, amt])
        elif kind == "items":
            oid, skus = x
            for j, s in enumerate(skus):
                c.execute("insert into raw_items values (?, ?, ?)", [f"{oid}-i{j}", oid, s])
        elif kind == "price":
            c.execute("update raw_products set price = price + ? where sku = ?", [x[1], x[0]])
        elif kind == "rename":
            c.execute("update raw_stores set name = ? where id = ?", [x[1], x[0]])
    c.close()


# ------------------------------------------------------------------ one history
SNAP_SQL = {
    "orders": "select id, epoch(ordered_at)::bigint, order_total::bigint, store_id from raw_orders",
    "items": "select order_id, sku from raw_items",
    "prices": "select sku, price::bigint from raw_products",
    "names": "select id, name from raw_stores",
}
DBT_SQL = ("select order_id, epoch(ordered_at)::bigint, round(order_total * 100)::bigint, "
           "coalesce(count_items, 0), case when subtotal is null then null "
           "else round(subtotal * 100)::bigint end, location_name from orders")


def q(db, sql):
    c = duckdb.connect(db, read_only=True)
    r = c.execute(sql).fetchall()
    c.close()
    return r


class Codes:
    """Strings (ids, skus, names) to the numbers the Lean model uses."""
    def __init__(self):
        self.m = {}
        self.inv = {}

    def __call__(self, s):
        if s not in self.m:
            self.m[s] = len(self.m) + 1
            self.inv[self.m[s]] = s
        return self.m[s]


def run_history(name, project, L, template, events):
    db = os.path.join(OUT, f"{name}.duckdb")
    shutil.copy(template, db)
    code = Codes()
    lines, dbt_tables, ok = [str(L)], [], []
    for k in range(len(CUTOFF_DAYS)):
        deliver(db, events, k)
        snap = {key: q(db, sql) for key, sql in SNAP_SQL.items()}
        lines.append("S")
        lines += [f"O {code(i)} {t} {a} {code(l)}" for i, t, a, l in snap["orders"]]
        lines += [f"I {code(o)} {code(s)}" for o, s in snap["items"]]
        lines += [f"P {code(s)} {p}" for s, p in snap["prices"]]
        lines += [f"N {code(l)} {code(n)}" for l, n in snap["names"]]
        ok.append(dbt("run", "--select", "orders", db=db, project=project))
        dbt_tables.append(sorted((code(i), t, a, n, s, code(nm)) for i, t, a, n, s, nm in q(db, DBT_SQL)))
    inp = os.path.join(OUT, f"{name}.in")
    open(inp, "w").write("\n".join(lines) + "\n")
    out = subprocess.run([CONFORM, inp], capture_output=True, text=True, check=True).stdout
    lean_tables, cur = [], None
    for ln in out.splitlines():
        if ln.startswith("R "):
            cur = []
            lean_tables.append(cur)
        else:
            i, t, a, n, s, nm = ln.split()
            cur.append((int(i), int(t), int(a), int(n), None if s == "-" else int(s), int(nm)))
    runs = []
    for k in range(len(CUTOFF_DAYS)):
        lt = sorted(lean_tables[k])
        runs.append({"run": k, "dbt_ok": ok[k], "agree": lt == dbt_tables[k], "rows": len(lt),
                     "only_dbt": [r for r in dbt_tables[k] if r not in lt][:3],
                     "only_lean": [r for r in lt if r not in dbt_tables[k]][:3]})
    os.remove(db)
    return {"runs": runs, "agree": all(r["agree"] for r in runs)}


def main():
    os.makedirs(OUT, exist_ok=True)
    os.makedirs(EVID, exist_ok=True)
    path = os.path.join(EVID, "conformance.json")
    results = json.load(open(path)) if os.path.exists(path) else {}
    for scen, (filt, L) in SCENARIOS.items():
        project = make_project(scen, filt)
        template, products = make_template(project)
        cases = dict(edge_cases(products))
        for n in range(TRIALS):
            cases[f"random_{2000 + n}"] = gen_trial(random.Random(2000 + n), products)
        res = results.setdefault(scen, {})
        for name, events in cases.items():
            if name in res:
                continue
            res[name] = run_history(f"{scen}_{name}", project, L, template, events)
            json.dump(results, open(path, "w"), indent=2, default=str)
            print(scen, name, "agree" if res[name]["agree"] else "DISAGREE", flush=True)
    runs = [r for s in results.values() for h in s.values() for r in h["runs"]]
    print("runs agreeing:", sum(r["agree"] for r in runs), "of", len(runs))


if __name__ == "__main__":
    sys.exit(main())
