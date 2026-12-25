"""Experiment 11, part 2: conformance of the corrected dbt model with the Lean model.

Generated histories run through the corrected dbt model on DuckDB, load by load (`dbt
snapshot`, then `dbt run -s orders`), and through the Lean reference `conformC`
(research/lean/MainC.lean), which runs `Corrected.incRun`, the definition
`corrected_always` is about. After every run the two `orders` tables are compared row by
row on: order id, ordered_at, order_total (cents), item count, subtotal (cents, or NULL),
location name and loaded_at. `order_cost` is not compared (supplies are not modelled).

The Lean side gets the dimension history from this script's own change log, not from
dbt's snapshot tables, so agreement also checks that the snapshots record the history.

`conformC` also prints a full refresh of every snapshot. A run is *stale* when the
incremental table differs from it. The proof predicts stale runs only in histories that
break an assumption; here the only broken one is assumption 4, by a backdated price change.

Each history: 12 orders at 2 stores, 4 loads (cutoffs 2017-09-08, 16, 24, 31; rows loaded in
a batch are stamped with its cutoff):
  * 30% of orders arrive late (1 to 15 days after ordered_at);
  * 30% of orders arrive before their items (1 to 15 days);
  * 20% of orders are corrected in a later load (new amount, restamped);
  * per load after the first: a price rise (p 0.3), a store rename (p 0.15), each effective
    half a day before the cutoff; and in `backdated` histories, a price rise dated 10 days
    back (p 0.5).
Plus hand-written edge cases. Seeds 3000..3000+N-1 are `forward`, 4000.. are `backdated`.

Run from transform/ (needs `lake build conformC` in research/lean):
  python ../research/experiments/11_corrected/conform_corrected.py
Settings: EXP11_TRIALS (default 20 per kind).
"""

import json, os, random, shutil, subprocess, sys, time
from datetime import datetime, timedelta, timezone
import duckdb

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import run as e11  # make_project, the loader's columns

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "output", "conformance")
EVID = os.path.join(HERE, "evidence")
PROJECT = os.getcwd()
CONFORM = os.path.abspath(os.path.join(HERE, "..", "..", "lean", ".lake", "build", "bin", "conformC"))
LOG = os.path.join(OUT, "logs.txt")
TRIALS = int(os.environ.get("EXP11_TRIALS", "20"))

CUSTOMER = "bdf28d91-60ca-4e33-999d-2dee6c9a530f"
STORES = ["74d66a05-2e08-41d6-b743-e5fe5ba754b4", "de4cda82-d821-4a4f-85f1-d88a6ea32fc2"]
CUTOFF_DAYS = [8, 16, 24, 31]
ORDERS_PER_TRIAL = 12
BASE = datetime(2017, 9, 1, tzinfo=timezone.utc) - timedelta(days=1)   # day d = BASE + d days
DIM0 = datetime(2000, 1, 1, tzinfo=timezone.utc)


def log(text):
    with open(LOG, "a") as f:
        f.write(text)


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


def at(day):
    return BASE + timedelta(days=day)


def ts(day):
    return at(day).strftime("%Y-%m-%d %H:%M:%S")


def epoch(d):
    return int(d.timestamp())


def make_template(project):
    db = os.path.join(OUT, "template.duckdb")
    if os.path.exists(db):
        os.remove(db)
    assert dbt("seed", db=db, project=project)
    c = duckdb.connect(db)
    c.execute("alter table raw_orders add column loaded_at timestamp")
    c.execute("alter table raw_items add column loaded_at timestamp")
    for t in ("raw_products", "raw_supplies", "raw_stores"):
        c.execute(f"alter table {t} add column updated_at timestamp default '2000-01-01 00:00:00'")
    c.execute("delete from raw_items")
    c.execute("delete from raw_orders")
    products = c.execute("select sku, price from raw_products order by sku").fetchall()
    stores = c.execute("select id, name from raw_stores").fetchall()
    c.close()
    assert dbt("run", "--select", "+orders", "--exclude", "orders", db=db, project=project)
    return db, products, stores


# An event is (day, kind, payload); it is delivered with the first load whose cutoff is
# after `day`. Kinds: order, items, correct, price, rename.
def gen_trial(rng, products, backdated):
    ev = []
    for i in range(ORDERS_PER_TRIAL):
        day = rng.uniform(1, 30)
        arrival = day + (rng.uniform(1, 15) if rng.random() < 0.3 else 0)
        skus = [rng.choice(products)[0] for _ in range(rng.randint(1, 3))]
        ev.append((arrival, "order", (f"o{i}", day, rng.choice(STORES), rng.randint(500, 3000))))
        ev.append((arrival + (rng.uniform(1, 15) if rng.random() < 0.3 else 0), "items", (f"o{i}", skus)))
        if rng.random() < 0.2:
            ev.append((arrival + rng.uniform(1, 15), "correct", (f"o{i}", rng.randint(500, 3000))))
    for cut in CUTOFF_DAYS[1:]:
        if rng.random() < 0.3:
            ev.append((cut - 0.5, "price", (rng.choice(products)[0], rng.randint(100, 300), cut - 0.5)))
        if rng.random() < 0.15:
            ev.append((cut - 0.5, "rename", (rng.choice(STORES), f"Renamed {cut}", cut - 0.5)))
        if backdated and rng.random() < 0.5:
            ev.append((cut - 0.5, "price", (rng.choice(products)[0], rng.randint(100, 300), cut - 10.5)))
    return ev


def edge_cases(products):
    sku = products[0][0]
    p, b = STORES
    return {
        "edge_late_items": [
            (2, "order", ("a", 2.5, p, 1000)),
            (5, "order", ("b", 5.5, p, 1000)), (5, "items", ("b", [sku])),
            (12, "items", ("a", [sku, sku]))],
        "edge_late_items_after_two_loads": [
            (2, "order", ("a", 2.5, p, 1000)),
            (10, "order", ("b", 10.5, p, 1000)), (10, "items", ("b", [sku])),
            (20, "order", ("c", 20.5, p, 1000)), (20, "items", ("c", [sku])),
            (27, "items", ("a", [sku]))],
        "edge_correction": [
            (2, "order", ("a", 2.5, p, 1000)), (2, "items", ("a", [sku])),
            (10, "order", ("b", 10.5, p, 1000)), (10, "items", ("b", [sku])),
            (20, "correct", ("a", 1500))],
        "edge_price_and_rename": [
            (2, "order", ("a", 2.5, b, 1000)), (2, "items", ("a", [sku])),
            (5, "order", ("c", 5.5, p, 1000)), (5, "items", ("c", [sku])),
            (12, "order", ("b", 12.5, b, 1000)), (12, "items", ("b", [sku])),
            (12, "price", (sku, 200, 11.5)), (12, "rename", (b, "Brooklyn Heights", 11.5))],
        "edge_backdated": [
            (2, "order", ("a", 2.5, p, 1000)), (2, "items", ("a", [sku])),
            (10, "order", ("b", 10.5, p, 1000)), (10, "items", ("b", [sku])),
            (20, "price", (sku, 200, 1.0))],
    }


def batch_of(day):
    for k, cut in enumerate(CUTOFF_DAYS):
        if day < cut:
            return k
    return None


def run_history(name, project, template, products, stores, events):
    db = os.path.join(OUT, f"{name}.duckdb")
    shutil.copy(template, db)
    code = {}

    def c_(s):
        return code.setdefault(s, len(code) + 1)

    price = dict(products)
    versions_p = [(sku, epoch(DIM0), pr) for sku, pr in products]
    versions_n = [(sid, epoch(DIM0), nm) for sid, nm in stores]
    lines, dbt_tables, ok = [], [], []
    loaded_t = []          # ordered_at of every order loaded so far
    broken = False         # assumption 4 broken in this history
    for k, cut in enumerate(CUTOFF_DAYS):
        la = ts(cut)
        c = duckdb.connect(db)
        for day, kind, x in events:
            if batch_of(day) != k:
                continue
            if kind == "order":
                oid, t, store, amt = x
                c.execute("insert into raw_orders (id, customer, ordered_at, store_id, subtotal, tax_paid, "
                          "order_total, loaded_at) values (?, ?, ?, ?, ?, ?, ?, ?)",
                          [oid, CUSTOMER, ts(t), store, amt, 0, amt, la])
            elif kind == "items":
                oid, skus = x
                for j, s in enumerate(skus):
                    c.execute("insert into raw_items (id, order_id, sku, loaded_at) values (?, ?, ?, ?)",
                              [f"{oid}-i{j}", oid, s, la])
            elif kind == "correct":
                oid, amt = x
                c.execute("update raw_orders set order_total = ?, subtotal = ?, loaded_at = ? where id = ?",
                          [amt, amt, la, oid])
            elif kind == "price":
                sku, up, eff = x
                price[sku] += up
                if any(t >= eff for t in loaded_t):
                    broken = True
                c.execute("update raw_products set price = ?, updated_at = ? where sku = ?", [price[sku], ts(eff), sku])
                versions_p.append((sku, epoch(at(eff)), price[sku]))
            elif kind == "rename":
                sid, nm, eff = x
                if any(t >= eff for t in loaded_t):
                    broken = True
                c.execute("update raw_stores set name = ?, updated_at = ? where id = ?", [nm, ts(eff), sid])
                versions_n.append((sid, epoch(at(eff)), nm))
        orders = c.execute("select id, epoch(ordered_at)::bigint, order_total::bigint, store_id, "
                           "epoch(loaded_at)::bigint from raw_orders").fetchall()
        its = c.execute("select order_id, sku, epoch(loaded_at)::bigint from raw_items").fetchall()
        c.close()
        loaded_t = [epoch(datetime.fromtimestamp(t, timezone.utc)) for _, t, _, _, _ in orders]
        loaded_t = [(t - epoch(BASE)) / 86400 for t in loaded_t]
        lines.append("S")
        lines += [f"O {c_(i)} {t} {a} {c_(l)} {x}" for i, t, a, l, x in orders]
        lines += [f"I {c_(o)} {c_(s)} {x}" for o, s, x in its]
        lines += [f"P {c_(s)} {f} {p}" for s, f, p in versions_p]
        lines += [f"N {c_(l)} {f} {c_(n)}" for l, f, n in versions_n]
        ok.append(dbt("snapshot", db=db, project=project) and dbt("run", "--select", "orders", db=db, project=project))
        con = duckdb.connect(db, read_only=True)
        rows = con.execute(
            "select order_id, epoch(ordered_at)::bigint, round(order_total * 100)::bigint, "
            "coalesce(count_items, 0), case when subtotal is null then null "
            "else round(subtotal * 100)::bigint end, location_name, epoch(loaded_at)::bigint from orders").fetchall()
        con.close()
        dbt_tables.append(sorted((c_(i), t, a, n, s, c_(nm), x) for i, t, a, n, s, nm, x in rows))
    inp = os.path.join(OUT, f"{name}.in")
    open(inp, "w").write("\n".join(lines) + "\n")
    out = subprocess.run([CONFORM, inp], capture_output=True, text=True, check=True).stdout
    tables = {"R": [], "F": []}
    cur = None
    for ln in out.splitlines():
        if ln[:2] in ("R ", "F "):
            cur = []
            tables[ln[0]].append(cur)
        else:
            i, t, a, n, s, nm, x = ln.split()
            cur.append((int(i), int(t), int(a), int(n), None if s == "-" else int(s), int(nm), int(x)))
    runs = []
    for k in range(len(CUTOFF_DAYS)):
        lt, ft = sorted(tables["R"][k]), sorted(tables["F"][k])
        runs.append({"run": k, "dbt_ok": ok[k], "agree": lt == dbt_tables[k], "rows": len(lt),
                     "stale": lt != ft,
                     "only_dbt": [r for r in dbt_tables[k] if r not in lt][:3],
                     "only_lean": [r for r in lt if r not in dbt_tables[k]][:3]})
    os.remove(db)
    return {"runs": runs, "agree": all(r["agree"] for r in runs), "assumption4_broken": broken}


def main():
    os.makedirs(OUT, exist_ok=True)
    os.makedirs(EVID, exist_ok=True)
    project = os.path.join(OUT, "project")
    if not os.path.exists(project):
        e11.OUT = os.path.join(OUT, "_p")
        shutil.copytree(e11.make_project("conformance", "corrected"), project)
    template, products, stores = make_template(project)
    cases = dict(edge_cases(products))
    for n in range(TRIALS):
        cases[f"forward_{3000 + n}"] = gen_trial(random.Random(3000 + n), products, False)
        cases[f"backdated_{4000 + n}"] = gen_trial(random.Random(4000 + n), products, True)
    path = os.path.join(EVID, "conformance.json")
    results = json.load(open(path)) if os.path.exists(path) else {}
    for name, events in cases.items():
        if name in results:
            continue
        results[name] = run_history(name, project, template, products, stores, events)
        json.dump(results, open(path, "w"), indent=2, default=str)
        r = results[name]
        print(name, "agree" if r["agree"] else "DISAGREE", "stale runs:", sum(x["stale"] for x in r["runs"]),
              "broken" if r["assumption4_broken"] else "", flush=True)
    runs = [x for h in results.values() for x in h["runs"]]
    print("runs agreeing:", sum(x["agree"] for x in runs), "of", len(runs))


if __name__ == "__main__":
    sys.exit(main())
