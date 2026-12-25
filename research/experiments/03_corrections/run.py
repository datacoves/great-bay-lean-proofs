"""Experiment 03: corrections to orders that were already loaded (Phase 3).

Experiment 02 showed that a reconciliation test catches orders that never reach
`orders`. This experiment tests the case it was expected to miss: the source
corrects an order that was already loaded (same id, same ordered_at, new amount).

Deterministic. Each scenario runs on its own temporary copy of the dbt project
under output/, so the repo's `orders.sql` is never modified. Steps per scenario:
  1. fresh DB: dbt seed, dbt build (baseline)
  2. batch 2: one new on-time order, and corrections in the source to two
     orders already loaded: one placed 1.5 days before the watermark, one 31 days
  3. incremental dbt build (models and all tests)
  4. copy of the same DB: full refresh, as the reference
  5. compare which corrections reached `orders`, and the test results

Scenarios:
  original        unmodified orders.sql, no extra tests
  original_tests  unmodified orders.sql + presence test (Experiment 02) + value test
  lookback        3-day lookback, no extra tests
  lookback_tests  3-day lookback + presence test + value test

Run from transform/ (after dbt deps):  python ../research/experiments/03_corrections/run.py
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

PRESENCE_TEST = """-- Source-to-target reconciliation (Experiment 02): every source order must reach `orders`.
-- Fails with one row per missing order.
select s.order_id, s.ordered_at
from {{ ref('inlet_orders') }} s
left join {{ ref('orders') }} t on s.order_id = t.order_id
where t.order_id is null
"""

VALUE_TEST = """-- Source-to-target value reconciliation: each order's amounts in `orders` must
-- match the source. Fails with one row per order whose amounts differ.
select s.order_id, s.order_total as source_total, t.order_total as target_total
from {{ ref('inlet_orders') }} s
join {{ ref('orders') }} t on s.order_id = t.order_id
where s.order_total is distinct from t.order_total
   or s.tax_paid is distinct from t.tax_paid
"""

# Watermark after the baseline is max(ordered_at) = 2017-08-31 19:32.
STORE = "74d66a05-2e08-41d6-b743-e5fe5ba754b4"      # Philadelphia
CUSTOMER = "bdf28d91-60ca-4e33-999d-2dee6c9a530f"
NEW_ORDERS = [("exp03-ontime", CUSTOMER, "2017-09-01 09:15:00", STORE, 1700, 102, 1802)]
NEW_ITEMS = [("exp03-item-1", "exp03-ontime", "JAF-002"), ("exp03-item-2", "exp03-ontime", "BEV-002")]
# Corrections to orders already loaded: (id, ordered_at, new subtotal, new tax, new total), in cents.
# Both were 400 / 24 / 424; the source re-states them as 1000 / 60 / 1060.
CORRECTIONS = [
    ("efe77d2d-e165-44c0-b887-6b5764fe4513", "2017-08-30 07:00:00", 1000, 60, 1060),  # 1.5 days before the watermark
    ("930d6f58-fc46-4cfb-a282-279444807ee2", "2017-07-31 07:00:00", 1000, 60, 1060),  # 31 days before the watermark
]
CORRECTED_IDS = {"corrected_1_5d": CORRECTIONS[0][0], "corrected_31d": CORRECTIONS[1][0]}

SCENARIOS = {
    "original": (ORIGINAL_FILTER, False),
    "original_tests": (ORIGINAL_FILTER, True),
    "lookback": (LOOKBACK_FILTER, False),
    "lookback_tests": (LOOKBACK_FILTER, True),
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
        open(os.path.join(dst, "tests", "reconcile_orders_to_source.sql"), "w").write(PRESENCE_TEST)
        open(os.path.join(dst, "tests", "reconcile_order_amounts_to_source.sql"), "w").write(VALUE_TEST)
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
    out = {}
    for label, oid in CORRECTED_IDS.items():
        out[label + "_order_total"] = c.sql(f"select round(cast(order_total as double), 2) from orders where order_id = '{oid}'").fetchall()[0][0]
    out["ontime_loaded"] = c.sql("select count(*) from orders where order_id = 'exp03-ontime'").fetchall()[0][0] == 1
    total = c.sql("select count(*), round(sum(order_total), 2) from orders").fetchall()[0]
    c.close()
    out["orders_rows"], out["revenue"] = total[0], total[1]
    return out


def run_scenario(name, filt, recon):
    project = make_project(name, filt, recon)
    inc_db = os.path.join(OUT, name, "incremental.duckdb")
    full_db = os.path.join(OUT, name, "full_refresh.duckdb")
    res = {"lookback_days": 3 if filt == LOOKBACK_FILTER else 0, "reconciliation_tests": recon}
    res["seed"] = dbt("seed", db=inc_db, project=project)
    res["baseline_build"] = dbt("build", "--exclude", "resource_type:seed", db=inc_db, project=project)
    c = duckdb.connect(inc_db)
    res["watermark_before_batch2"] = str(c.sql("select max(ordered_at) from orders").fetchall()[0][0])
    c.executemany("insert into raw_orders values (?, ?, ?, ?, ?, ?, ?)", NEW_ORDERS)
    c.executemany("insert into raw_items values (?, ?, ?)", NEW_ITEMS)
    for oid, ts, sub, tax, tot in CORRECTIONS:
        n = c.execute("update raw_orders set subtotal = ?, tax_paid = ?, order_total = ? where id = ? and ordered_at = ?",
                      [sub, tax, tot, oid, ts]).fetchall()[0][0]
        assert n == 1, f"correction target {oid} not found"
    c.close()
    shutil.copy(inc_db, full_db)
    res["incremental_build"] = dbt("build", "--exclude", "resource_type:seed", db=inc_db, project=project)
    res["full_refresh_build"] = dbt("build", "--exclude", "resource_type:seed", "--full-refresh", db=full_db, project=project)
    inc, full = loaded(inc_db), loaded(full_db)
    res["incremental"], res["full_refresh"] = inc, full
    res["difference_full_minus_incremental"] = {"orders": full["orders_rows"] - inc["orders_rows"],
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
        print(name, json.dumps(results[name]["incremental"]), results[name]["incremental_build"]["summary"], results[name]["incremental_build"]["failed_tests"], flush=True)


if __name__ == "__main__":
    sys.exit(main())
