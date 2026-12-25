"""Experiment 15: adjustment records (D10) and the period close (D11). Phase 10b, second half.

Runs Experiment 11's corrected model plus four files from `settle/`: the `adjustments` and
`revenue_by_month` models and two checks, `assert_closed_periods_unchanged` and
`assert_settling_periods_match_source`. `research/lean/GreatBay/Settle.lean` proves that a
closed month's revenue never changes while its orders are unchanged and adjustments are
booked later, and that the close check is exactly the drift check.

August 2017 is the period being settled. Scenarios:
  adjustment_after_close   August closes; a +$6.36 correction to an August order is booked on
                           09-02 as an adjustment. Every check passes; August's revenue is
                           unchanged and September's carries the correction.
  late_change_after_close  August closes; the same correction arrives as an update to the
                           order itself. assert_closed_periods_unchanged must fail.
  missed_delete_marker     an August order is hard-deleted at the source with no delete
                           marker. Per-run checks pass; when August enters its settle window,
                           assert_settling_periods_match_source must fail.

Run from transform/ (after dbt deps):
  python ../research/experiments/15_settle/run.py [scenario ...]
CI: EXP15_EVIDENCE moves the output; EXP15_MUTATE=nocheck is the broken copy (the closed-period
check removed), which must miss late_change_after_close.
"""

import json, os, shutil, sys
import duckdb

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "11_corrected"))
import run as e11  # noqa: E402

OUT = os.environ.get("EXP15_EVIDENCE", os.path.join(HERE, "output"))
MUTATE = os.environ.get("EXP15_MUTATE", "")
e11.OUT = OUT
e11.LOG = os.path.join(OUT, "logs.txt")
L, B1, C2 = e11.L, e11.B1, e11.C2

AUG_ORDER = "(select min(id) from raw_orders where ordered_at >= '2017-08-01' and ordered_at < '2017-09-01')"
CLOSE_AUG = e11.sql(
    "insert into raw_period_close select date '2017-08-01', 'closed', count(*), sum(order_total) "
    "from orders where ordered_at >= '2017-08-01' and ordered_at < '2017-09-01'")
SETTLE_AUG = e11.sql("insert into raw_period_close values (date '2017-08-01', 'settling', null, null)")

SCENARIOS = {
    "adjustment_after_close": [
        [CLOSE_AUG] + B1,
        [e11.sql(f"insert into raw_adjustments select 'adj-1', {AUG_ORDER}, 6.36, "
                 f"timestamp '2017-09-02 09:00:00', timestamp '{L(2)}'")] + C2],
    "late_change_after_close": [
        [CLOSE_AUG] + B1,
        [e11.sql(f"update raw_orders set order_total = order_total + 636, loaded_at = '{L(2)}' "
                 f"where id = {AUG_ORDER}")] + C2],
    "missed_delete_marker": [
        [e11.sql(f"delete from raw_orders where id = {AUG_ORDER}")] + B1,
        [SETTLE_AUG] + C2],
}

_make_project_e11 = e11.make_project


def make_project(name, model):
    dst = _make_project_e11(name, "corrected")
    src = os.path.join(HERE, "settle")
    os.makedirs(os.path.join(dst, "models", "research"), exist_ok=True)
    for f in ("_research_sources.yml", "adjustments.sql", "revenue_by_month.sql"):
        shutil.copy(os.path.join(src, f), os.path.join(dst, "models", "research"))
    tests = ["assert_settling_periods_match_source.sql"]
    if MUTATE != "nocheck":
        tests.append("assert_closed_periods_unchanged.sql")
    for f in tests:
        shutil.copy(os.path.join(src, f), os.path.join(dst, "tests"))
    return dst


e11.make_project = make_project


def template():
    path = os.path.join(OUT, "template.duckdb")
    if os.path.exists(path):
        return path
    tmp = e11.template()
    c = duckdb.connect(tmp)
    c.execute("create table raw_adjustments (id varchar, order_id varchar, amount double, "
              "booked_at timestamp, loaded_at timestamp)")
    c.execute("create table raw_period_close (period date, state varchar, order_count bigint, "
              "order_total double)")
    c.close()
    return path


def revenue(db):
    c = duckdb.connect(db, read_only=True)
    rows = c.sql("select period::date::varchar, round(orders_total, 2), round(adjustments_total, 2)::double, "
                 "round(revenue, 2)::double from revenue_by_month where period >= '2017-08-01' "
                 "order by period").fetchall()
    close = c.sql("select period::varchar, state, order_count, round(order_total, 2) "
                  "from raw_period_close").fetchall()
    c.close()
    return {"revenue_by_month": rows, "period_close": close}


def main():
    only = sys.argv[1:] or list(SCENARIOS)
    os.makedirs(OUT, exist_ok=True)
    tmpl = template()
    path = os.path.join(OUT, "results.json")
    results = json.load(open(path)) if os.path.exists(path) else {}
    for name in only:
        shutil.rmtree(os.path.join(OUT, name), ignore_errors=True)
        r = e11.run_one(name, "corrected", SCENARIOS[name], tmpl)
        r["revenue"] = revenue(os.path.join(OUT, name, "corrected", "incremental.duckdb"))
        results[name] = {"settle": r}
        json.dump(results, open(path, "w"), indent=2, default=str)
        print(name, "rows differing:", r["comparison"]["rows_differing"],
              [b["summary"] for b in r["builds"]], [b["failed"] for b in r["builds"]],
              r["revenue"], flush=True)


if __name__ == "__main__":
    sys.exit(main())
