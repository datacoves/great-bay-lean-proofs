"""Experiment 01: a late-arriving order in Great Bay's incremental `orders` model.

Deterministic. Steps:
  1. fresh DB: dbt seed, dbt build (baseline)
  2. ingest batch 2 into the raw tables: one on-time order and one late order
     whose ordered_at is older than the current incremental watermark
  3. incremental run of orders and everything downstream, then dbt test
  4. copy of the same DB: full refresh of the same models
  5. compare incremental vs full refresh: order counts and revenue
Run from transform/:  python ../research/experiments/01_late_order/run.py
"""
import json, os, shutil, subprocess, sys
import duckdb

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "output")
DBT = os.environ.get("DBT_BIN", "dbt")
INC_DB = os.path.join(OUT, "incremental.duckdb")
FULL_DB = os.path.join(OUT, "full_refresh.duckdb")

# Batch 2. Watermark after the baseline is max(ordered_at) = 2017-08-31 19:32.
STORE = "74d66a05-2e08-41d6-b743-e5fe5ba754b4"      # Philadelphia
CUSTOMER = "bdf28d91-60ca-4e33-999d-2dee6c9a530f"
BATCH2_ORDERS = [
    # on time: after the watermark
    ("exp01-order-ontime", CUSTOMER, "2017-09-01 09:15:00", STORE, 1700, 102, 1802),
    # late: placed 2017-08-20, delivered by the source after the watermark moved on
    ("exp01-order-late", CUSTOMER, "2017-08-20 12:00:00", STORE, 2100, 126, 2226),
]
BATCH2_ITEMS = [
    ("exp01-item-1", "exp01-order-ontime", "JAF-002"),   # 11.00
    ("exp01-item-2", "exp01-order-ontime", "BEV-002"),   # 5.00
    ("exp01-item-3", "exp01-order-late", "JAF-004"),     # 14.00
    ("exp01-item-4", "exp01-order-late", "BEV-004"),     # 7.00
]


def dbt(*args, db):
    env = dict(os.environ, GB_DB=db, DBT_SCHEMA="main")
    cmd = [DBT, *args]
    log = os.path.join(OUT, "logs.txt")
    with open(log, "a") as f:
        f.write(f"\n$ GB_DB={os.path.basename(db)} {' '.join(cmd)}\n")
        r = subprocess.run(cmd, env=env, capture_output=True, text=True)
        f.write(r.stdout + r.stderr)
    summary = [l for l in r.stdout.splitlines() if "Done. PASS=" in l]
    return r.returncode, (summary[-1].split("  ", 1)[-1] if summary else r.stdout[-400:])


def metrics(db):
    c = duckdb.connect(db, read_only=True)
    q = lambda s: c.sql(s).fetchall()[0]
    m = {
        "orders_rows": q("select count(*) from orders")[0],
        "source_orders": q("select count(*) from inlet_orders")[0],
        "revenue_order_total": round(q("select sum(order_total) from orders")[0], 2),
        "revenue_subtotal": round(q("select sum(subtotal) from orders")[0], 2),
        "aug_2017_orders": q("select count(*) from orders where ordered_at >= '2017-08-01' and ordered_at < '2017-09-01'")[0],
        "aug_2017_revenue": round(q("select sum(order_total) from orders where ordered_at >= '2017-08-01' and ordered_at < '2017-09-01'")[0], 2),
        "late_order_present": q("select count(*) from orders where order_id='exp01-order-late'")[0],
        "ontime_order_present": q("select count(*) from orders where order_id='exp01-order-ontime'")[0],
        "customer_lifetime_spend": round(q(f"select lifetime_spend from customers where customer_id='{CUSTOMER}'")[0], 2),
        "customer_lifetime_orders": q(f"select count_lifetime_orders from customers where customer_id='{CUSTOMER}'")[0],
    }
    c.close()
    return m


def main():
    shutil.rmtree(OUT, ignore_errors=True)
    os.makedirs(OUT)
    results = {}
    results["1_seed"] = dbt("seed", db=INC_DB)
    results["1_build_baseline"] = dbt("build", "--exclude", "resource_type:seed", db=INC_DB)
    results["baseline_metrics"] = metrics(INC_DB)
    c = duckdb.connect(INC_DB)
    results["watermark_before_batch2"] = str(c.sql("select max(ordered_at) from orders").fetchall()[0][0])
    c.executemany("insert into raw_orders values (?, ?, ?, ?, ?, ?, ?)", BATCH2_ORDERS)
    c.executemany("insert into raw_items values (?, ?, ?)", BATCH2_ITEMS)
    c.close()
    shutil.copy(INC_DB, FULL_DB)
    results["3_incremental_build"] = dbt("build", "--exclude", "resource_type:seed", db=INC_DB)
    results["4_full_refresh_build"] = dbt("build", "--exclude", "resource_type:seed", "--full-refresh", db=FULL_DB)
    inc, full = metrics(INC_DB), metrics(FULL_DB)
    results["incremental_metrics"], results["full_refresh_metrics"] = inc, full
    results["difference_full_minus_incremental"] = {
        k: round(full[k] - inc[k], 2) for k in inc if isinstance(inc[k], (int, float))
    }
    with open(os.path.join(OUT, "results.json"), "w") as f:
        json.dump(results, f, indent=2, default=str)
    print(json.dumps(results, indent=2, default=str))


if __name__ == "__main__":
    sys.exit(main())
