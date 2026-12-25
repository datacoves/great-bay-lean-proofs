"""Experiment 02: conventional fixes for the late-arriving order (Phase 3).

Tests two common fixes against the defect reproduced in Experiment 01:
  A. a 3-day lookback window on the incremental filter of `orders`
  B. a source-to-target reconciliation test (every source order must be in `orders`)

Deterministic. Each scenario runs on its own temporary copy of the dbt project
under output/, so the repo's `orders.sql` is never modified. Steps per scenario:
  1. fresh DB: dbt seed, dbt build (baseline)
  2. ingest batch 2: one on-time order, one order 2 days late, one 11 days late
  3. incremental dbt build (models and all tests)
  4. copy of the same DB: full refresh, as the reference
  5. compare which batch-2 orders were loaded, and the test results

Scenarios:
  original            unmodified orders.sql, no reconciliation test
  original_recon      unmodified orders.sql + reconciliation test
  lookback            3-day lookback, no reconciliation test
  lookback_recon      3-day lookback + reconciliation test

Run from transform/ (after dbt deps):  python ../research/experiments/02_conventional_fixes/run.py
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

RECON_TEST = """-- Source-to-target reconciliation: every source order must reach `orders`.
-- Fails with one row per missing order.
select s.order_id, s.ordered_at
from {{ ref('inlet_orders') }} s
left join {{ ref('orders') }} t on s.order_id = t.order_id
where t.order_id is null
"""

# Watermark after the baseline is max(ordered_at) = 2017-08-31 19:32.
STORE = "74d66a05-2e08-41d6-b743-e5fe5ba754b4"      # Philadelphia
CUSTOMER = "bdf28d91-60ca-4e33-999d-2dee6c9a530f"
BATCH2_ORDERS = [
    ("exp02-ontime", CUSTOMER, "2017-09-01 09:15:00", STORE, 1700, 102, 1802),
    ("exp02-late-2d", CUSTOMER, "2017-08-29 19:00:00", STORE, 1100, 66, 1166),
    ("exp02-late-11d", CUSTOMER, "2017-08-20 12:00:00", STORE, 2100, 126, 2226),
]
BATCH2_ITEMS = [
    ("exp02-item-1", "exp02-ontime", "JAF-002"),     # 11.00
    ("exp02-item-2", "exp02-ontime", "BEV-002"),     # 5.00
    ("exp02-item-3", "exp02-late-2d", "JAF-002"),    # 11.00
    ("exp02-item-4", "exp02-late-11d", "JAF-004"),   # 14.00
    ("exp02-item-5", "exp02-late-11d", "BEV-004"),   # 7.00
]
BATCH2_IDS = [o[0] for o in BATCH2_ORDERS]

SCENARIOS = {
    "original": (ORIGINAL_FILTER, False),
    "original_recon": (ORIGINAL_FILTER, True),
    "lookback": (LOOKBACK_FILTER, False),
    "lookback_recon": (LOOKBACK_FILTER, True),
}


def make_project(name, filt, recon):
    dst = os.path.join(OUT, name, "project")
    shutil.copytree(PROJECT, dst, ignore=shutil.ignore_patterns("target", "logs", "*.duckdb"))
    path = os.path.join(dst, "models", "L2_bays", "orders.sql")
    sql = open(path).read()
    assert ORIGINAL_FILTER in sql, "orders.sql no longer matches the baseline"
    open(path, "w").write(sql.replace(ORIGINAL_FILTER, filt))
    if recon:
        os.makedirs(os.path.join(dst, "tests"), exist_ok=True)
        open(os.path.join(dst, "tests", "reconcile_orders_to_source.sql"), "w").write(RECON_TEST)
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


def loaded(db):
    c = duckdb.connect(db, read_only=True)
    rows = c.sql("select order_id from orders where order_id like 'exp02-%'").fetchall()
    total = c.sql("select count(*), round(sum(order_total), 2) from orders").fetchall()[0]
    c.close()
    ids = {r[0] for r in rows}
    return {"loaded": {i: i in ids for i in BATCH2_IDS}, "orders_rows": total[0], "revenue": total[1]}


def run_scenario(name, filt, recon):
    project = make_project(name, filt, recon)
    inc_db = os.path.join(OUT, name, "incremental.duckdb")
    full_db = os.path.join(OUT, name, "full_refresh.duckdb")
    res = {"lookback_days": 3 if filt == LOOKBACK_FILTER else 0, "reconciliation_test": recon}
    res["seed"] = dbt("seed", db=inc_db, project=project)
    res["baseline_build"] = dbt("build", "--exclude", "resource_type:seed", db=inc_db, project=project)
    c = duckdb.connect(inc_db)
    res["watermark_before_batch2"] = str(c.sql("select max(ordered_at) from orders").fetchall()[0][0])
    c.executemany("insert into raw_orders values (?, ?, ?, ?, ?, ?, ?)", BATCH2_ORDERS)
    c.executemany("insert into raw_items values (?, ?, ?)", BATCH2_ITEMS)
    c.close()
    shutil.copy(inc_db, full_db)
    res["incremental_build"] = dbt("build", "--exclude", "resource_type:seed", db=inc_db, project=project)
    res["full_refresh_build"] = dbt("build", "--exclude", "resource_type:seed", "--full-refresh", db=full_db, project=project)
    inc, full = loaded(inc_db), loaded(full_db)
    res["incremental"], res["full_refresh"] = inc, full
    res["missing_vs_full_refresh"] = {"orders": full["orders_rows"] - inc["orders_rows"],
                                      "revenue": round(full["revenue"] - inc["revenue"], 2)}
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
        print(name, json.dumps(results[name]["incremental"]), results[name]["incremental_build"]["summary"], flush=True)


if __name__ == "__main__":
    sys.exit(main())
