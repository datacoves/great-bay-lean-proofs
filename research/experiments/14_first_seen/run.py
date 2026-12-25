"""Experiment 14: dimension versions dated by first-seen time (Phase 10b, decision D10).

Experiment 11's corrected model snapshots products, supplies and stores with the timestamp
strategy on the source's `updated_at`. A backdated `updated_at` then reaches back to orders
already loaded: in Experiment 11's `backdated_change`, 385 orders differ from a full refresh
and no test notices.

D10 says a change takes effect from when it was entered; past orders are never restated
automatically. This experiment dates every dimension version by the loader's `loaded_at`
(when the change was first seen) instead. `research/lean/GreatBay/FirstSeen.lean` proves that
the corrected model then equals a full refresh with backdating allowed, as long as the
snapshot is never rebuilt and two checks pass on every load:
`assert_orders_not_future_dated` (Experiment 11) and `assert_dims_loaded_at_forward` (new).

Two models run on the same raw data:
  corrected   Experiment 11's corrected model (snapshots on `updated_at`)
  first_seen  the same model, snapshots on `loaded_at`, plus `stamp_log` and the new check

Scenarios (batches reuse Experiment 11's orders):
  backdated_change     the JAF-002 price rise is dated 2017-08-15 at the source, loaded 09-02
  price_change         the same rise dated 2017-09-02, loaded 09-02 (control)
  location_rename      Brooklyn becomes Brooklyn Heights (control)
  dims_stamped_behind  negative control: the price row is stamped 2017-08-20, behind orders
                       already loaded (the loader's clock went backwards)
  snapshot_rebuilt     negative control: after the backdated change, the snapshots are
                       dropped and rebuilt from the current source before the full refresh

Run from transform/ (after dbt deps):
  python ../research/experiments/14_first_seen/run.py [scenario ...]
"""

import json, os, shutil, sys
import duckdb

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "11_corrected"))
import run as e11  # noqa: E402  (Experiment 11's runner: projects, dbt, compare)

# CI: EXP14_MODELS=first_seen runs one model; EXP14_EVIDENCE moves the output;
# EXP14_MUTATE=updated_at is the broken copy (first_seen snapshots back on `updated_at`).
OUT = os.environ.get("EXP14_EVIDENCE", os.path.join(HERE, "output"))
e11.OUT = OUT
e11.LOG = os.path.join(OUT, "logs.txt")
MODELS = os.environ.get("EXP14_MODELS", "corrected,first_seen").split(",")
MUTATE = os.environ.get("EXP14_MUTATE", "")
L = e11.L
B1, C2 = e11.B1, e11.C2
LOC = e11.BROOKLYN

_make_project_e11 = e11.make_project


def make_project(name, model):
    if model != "first_seen":
        return _make_project_e11(name, model)
    tmp = name + "__first_seen_tmp"
    dst = _make_project_e11(tmp, "corrected")
    # e11 writes under <name>/corrected/project; move it to <name>/first_seen/project.
    final = os.path.join(OUT, name, "first_seen", "project")
    shutil.rmtree(final, ignore_errors=True)
    os.makedirs(os.path.dirname(final), exist_ok=True)
    shutil.move(dst, final)
    shutil.rmtree(os.path.join(OUT, tmp), ignore_errors=True)
    if MUTATE != "updated_at":
        for snap in ("snap_products", "snap_supplies", "snap_stores"):
            e11.replace_once(os.path.join(final, "snapshots", snap + ".sql"),
                             "updated_at='updated_at'", "updated_at='loaded_at'")
    src = os.path.join(HERE, "first_seen")
    os.makedirs(os.path.join(final, "models", "research"), exist_ok=True)
    shutil.copy(os.path.join(src, "stamp_log.sql"), os.path.join(final, "models", "research"))
    shutil.copy(os.path.join(src, "assert_dims_loaded_at_forward.sql"), os.path.join(final, "tests"))
    return final


e11.make_project = make_project


def template():
    path = os.path.join(OUT, "template.duckdb")
    if os.path.exists(path):
        return path
    tmp = e11.template()  # seeds, plus loaded_at on orders/items and updated_at on dims
    c = duckdb.connect(tmp)
    for t in ("raw_products", "raw_supplies", "raw_stores"):
        c.execute(f"alter table {t} add column loaded_at timestamp default '{e11.DIM0}'")
    c.close()
    return path


def price(updated, loaded):
    return e11.sql(f"update raw_products set price = 1200, updated_at = '{updated}', "
                   f"loaded_at = '{loaded}' where sku = 'JAF-002'")


SCENARIOS = {
    "backdated_change": [B1, [price("2017-08-15 00:00:00", L(2))] + C2],
    "price_change": [B1, [price("2017-09-02 00:00:00", L(2))] + C2],
    "location_rename": [[e11.order("exp11-b", "2017-09-01 18:00:00", L(1), LOC), e11.items("exp11-b", L(1))],
                        [e11.sql(f"update raw_stores set name = 'Brooklyn Heights', "
                                 f"updated_at = '2017-09-02 00:00:00', loaded_at = '{L(2)}' "
                                 f"where id = '{LOC}'"),
                         e11.order("exp11-c", "2017-09-02 10:00:00", L(2), LOC), e11.items("exp11-c", L(2))]],
    "dims_stamped_behind": [B1, [price("2017-08-20 00:00:00", "2017-08-20 00:00:00")] + C2],
    "snapshot_rebuilt": [B1, [price("2017-08-15 00:00:00", L(2))] + C2],
}


def run_one(name, model, batches, tmpl):
    if name != "snapshot_rebuilt":
        return e11.run_one(name, model, batches, tmpl)
    # As e11.run_one, but drop the snapshots before the full refresh.
    project = make_project(name, model)
    inc_db = os.path.join(OUT, name, model, "incremental.duckdb")
    full_db = os.path.join(OUT, name, model, "full_refresh.duckdb")
    shutil.copy(tmpl, inc_db)
    res = {"builds": []}
    res["baseline_build"] = e11.dbt("build", "--exclude", "resource_type:seed", db=inc_db, project=project)
    for batch in batches:
        e11.apply(inc_db, batch)
        res["builds"].append(e11.dbt("build", "--exclude", "resource_type:seed", db=inc_db, project=project))
    shutil.copy(inc_db, full_db)
    c = duckdb.connect(full_db)
    for snap in ("snap_products", "snap_supplies", "snap_stores"):
        c.execute(f"drop table {snap}")
    c.close()
    res["full_refresh_build"] = e11.dbt("build", "--exclude", "resource_type:seed", "--full-refresh",
                                        db=full_db, project=project)
    res["comparison"] = e11.compare(inc_db, full_db)
    return res


def main():
    only = sys.argv[1:] or list(SCENARIOS)
    os.makedirs(OUT, exist_ok=True)
    tmpl = template()
    path = os.path.join(OUT, "results.json")
    results = json.load(open(path)) if os.path.exists(path) else {}
    for name in only:
        results.setdefault(name, {})
        for model in MODELS:
            shutil.rmtree(os.path.join(OUT, name, model), ignore_errors=True)
            r = run_one(name, model, SCENARIOS[name], tmpl)
            results[name][model] = r
            json.dump(results, open(path, "w"), indent=2, default=str)
            cmp_ = r["comparison"]
            print(name, model, "rows differing:", cmp_["rows_differing"],
                  json.dumps({k: v for k, v in cmp_["difference_full_minus_incremental"].items() if v},
                             default=str),
                  [b["summary"] for b in r["builds"]], [b["failed"] for b in r["builds"]],
                  "full refresh:", r["full_refresh_build"]["summary"], flush=True)


if __name__ == "__main__":
    sys.exit(main())
