"""Experiment 13: duplicates removed at L1, and load stamps checked on every load (Phase 10a).

The independent review (research/REVIEW.md) says to assume duplicates get loaded. The corrected model
of Experiment 11 assumed one row per order (assumption 5). This experiment moves that into
the model and adds the run-time check for assumption 1:

  * `inlet_orders` keeps each order's latest load:
        qualify row_number() over (partition by order_id order by loaded_at desc) = 1
    proved in research/lean/GreatBay/Dedup.lean (`latest_iff`, `corrected_always_dedup`).
  * `assert_raw_orders_no_conflicting_versions`: no order has two different rows with the same
    `loaded_at` (the one case the dedup cannot settle; exact copies are fine).
  * `order_load_log` + `assert_loaded_at_forward`: every order or item row first seen in this
    run is stamped at or after the newest stamp seen in earlier runs (assumption 1). `orders`
    depends on the log, so a failure blocks the run instead of letting it go stale.

The raw tables are append-only here, as the reviewer describes real loaders: a replay or a correction
arrives as a new row, not an update in place. Each scenario runs on the Experiment 11
corrected model as it is ("corrected") and with the changes above ("dedup"), and the final
incremental table is compared with a full refresh, using Experiment 11's harness.

Scenarios:
  dup_same_load        an order is delivered twice in one load (exact copy, same loaded_at)
  dup_replayed         an order loaded on day 1 is sent again, unchanged, on day 2
  correction_appended  an order is corrected by sending a new row on day 2 (no update in place)
  conflicting_tie      negative control: two different versions of one order, same loaded_at
  stamp_behind         negative control: a new order arrives on day 3 stamped as day 1

Run from transform/ (after dbt deps):
  python ../research/experiments/13_dedup/run.py [scenario ...]
Settings: EXP13_MODELS (default corrected,dedup), EXP13_EVIDENCE (folder for results.json),
EXP13_MUTATE=noqualify (research CI's broken copy: the dedup line removed).
"""

import importlib.util, json, os, shutil, sys
import duckdb

HERE = os.path.dirname(os.path.abspath(__file__))
spec = importlib.util.spec_from_file_location(
    "exp11", os.path.join(HERE, "..", "11_corrected", "run.py"))
e11 = importlib.util.module_from_spec(spec)
spec.loader.exec_module(e11)

OUT = os.path.join(HERE, "output")
e11.OUT = OUT
e11.LOG = os.path.join(OUT, "logs.txt")
MODELS = os.environ.get("EXP13_MODELS", "corrected,dedup").split(",")
MUTATE = os.environ.get("EXP13_MUTATE", "")  # "noqualify": CI's broken copy, the dedup line removed
DEDUP = os.path.join(HERE, "dedup")
L, items, CUSTOMER, STORE = e11.L, e11.items, e11.CUSTOMER, e11.STORE


def order(oid, ts, la, total=1802):
    return ("order", (oid, CUSTOMER, ts, STORE, 1700, total - 1700, total, la))


B = order("exp13-b", "2017-09-01 18:00:00", L(1))
OLD = order("exp13-old", "2017-09-01 12:00:00", L(1))
C2 = [order("exp13-c", "2017-09-02 10:00:00", L(2)), items("exp13-c", L(2))]
C3 = [order("exp13-d", "2017-09-03 10:00:00", L(3)), items("exp13-d", L(3))]

SCENARIOS = {
    "dup_same_load": [[B, B, items("exp13-b", L(1))], C2],
    "dup_replayed": [[B, items("exp13-b", L(1))],
                     [order("exp13-b", "2017-09-01 18:00:00", L(2))] + C2],
    "correction_appended": [[OLD, items("exp13-old", L(1)), B, items("exp13-b", L(1))],
                            [order("exp13-old", "2017-09-01 12:00:00", L(2), total=2438)] + C2],
    "conflicting_tie": [[B, order("exp13-b", "2017-09-01 18:00:00", L(1), total=2438),
                         items("exp13-b", L(1))], C2],
    "stamp_behind": [[B, items("exp13-b", L(1))], C2,
                     [order("exp13-late", "2017-09-02 12:00:00", L(1)), items("exp13-late", L(1))] + C3],
}


ORIG_MAKE = e11.make_project


def make_project(name, model):
    """Experiment 11's corrected project, plus (for "dedup") the L1 changes of this experiment."""
    tmp = ORIG_MAKE(f"_tmp_{name}_{model}", "corrected")
    final = os.path.join(OUT, name, model, "project")
    shutil.rmtree(final, ignore_errors=True)
    os.makedirs(os.path.dirname(final), exist_ok=True)
    shutil.move(tmp, final)
    shutil.rmtree(os.path.join(OUT, f"_tmp_{name}_{model}"), ignore_errors=True)
    if model == "dedup":
        shutil.copy(os.path.join(DEDUP, "inlet_orders.sql"),
                    os.path.join(final, "models", "L1_inlets", "inlet_orders.sql"))
        if MUTATE == "noqualify":
            e11.replace_once(os.path.join(final, "models", "L1_inlets", "inlet_orders.sql"),
                             "qualify row_number() over (partition by order_id order by loaded_at desc) = 1",
                             "")
        shutil.copy(os.path.join(DEDUP, "order_load_log.sql"),
                    os.path.join(final, "models", "L1_inlets", "order_load_log.sql"))
        for t in ("assert_raw_orders_no_conflicting_versions.sql", "assert_loaded_at_forward.sql"):
            shutil.copy(os.path.join(DEDUP, t), os.path.join(final, "tests", t))
        e11.replace_once(os.path.join(final, "models", "L2_bays", "orders.sql"),
                         "{{\n    config(",
                         "-- depends_on: {{ ref('order_load_log') }}\n{{\n    config(")
    return final


def run_one(name, model, batches, tmpl):
    e11.make_project = make_project
    r = e11.run_one(name, model, batches, tmpl)
    c = duckdb.connect(os.path.join(OUT, name, model, "incremental.duckdb"), read_only=True)
    r["incremental_rows"], r["incremental_distinct_orders"] = c.sql(
        "select count(*), count(distinct order_id) from orders").fetchall()[0]
    r["exp13_rows"] = c.sql("select order_id, round(order_total, 2), loaded_at::varchar from orders "
                            "where order_id like 'exp13-%' order by 1, 3").fetchall()
    c.close()
    return r


def main():
    only = sys.argv[1:] or list(SCENARIOS)
    os.makedirs(OUT, exist_ok=True)
    e11.make_project = ORIG_MAKE
    tmpl = e11.template()
    path = os.path.join(os.environ.get("EXP13_EVIDENCE", os.path.join(HERE, "evidence")), "results.json")
    os.makedirs(os.path.dirname(path), exist_ok=True)
    results = json.load(open(path)) if os.path.exists(path) else {}
    for name in only:
        results.setdefault(name, {})
        for model in MODELS:
            shutil.rmtree(os.path.join(OUT, name, model), ignore_errors=True)
            r = run_one(name, model, SCENARIOS[name], tmpl)
            results[name][model] = r
            json.dump(results, open(path, "w"), indent=2, default=str)
            print(name, model, "rows differing:", r["comparison"]["rows_differing"],
                  "rows/orders:", r["incremental_rows"], r["incremental_distinct_orders"],
                  [b["summary"] for b in r["builds"]], [b["failed"] for b in r["builds"]],
                  r["exp13_rows"], flush=True)


if __name__ == "__main__":
    sys.exit(main())
