"""Experiment 18: freeze old orders, delete and reload the last 60 days.

Part 1. Two models reload every order placed in the last 60 days and leave older ones alone:
  today_price  the repo's `orders`, which joins to the current price
  snapshots    Experiment 14's model, with price versions dated by load time
Each scenario changes one thing in the source, runs one reload with all tests, and compares the
table with a full refresh and with the table before the reload.

Part 2. `assert_load_stamps_move_forward` on Experiment 11's corrected model: an order that
arrives late with a correct load stamp, and one stamped behind rows already loaded.

Run from transform/ (after dbt deps):
  python ../research/experiments/18_freeze_and_reload/run.py
"""

import importlib.util, json, os, shutil
import duckdb

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "output")
shutil.rmtree(OUT, ignore_errors=True)
os.makedirs(OUT)
os.environ["EXP14_EVIDENCE"] = OUT
spec = importlib.util.spec_from_file_location("e14", os.path.join(HERE, "..", "14_first_seen", "run.py"))
e14 = importlib.util.module_from_spec(spec)
spec.loader.exec_module(e14)
e11 = e14.e11
L = e11.L
BUILD = ("build", "--exclude", "resource_type:seed")

CUTOFF = "(select max(ordered_at) - interval 60 day from {{ ref('inlet_orders') }})"
CONFIG = "        unique_key = 'order_id'\n    )"
CONFIG_RELOAD = ("        unique_key = 'order_id',\n        pre_hook = \"{% if is_incremental() %}"
                 "delete from {{ this }} where ordered_at >= " + CUTOFF + "{% endif %}\"\n    )")


def add_test(project, name):
    os.makedirs(os.path.join(project, "tests"), exist_ok=True)
    shutil.copy(os.path.join(HERE, "tests", name), os.path.join(project, "tests"))


def reload_project(model):
    project = e14.make_project("reload", "original" if model == "today_price" else "first_seen")
    path = os.path.join(project, "models", "L2_bays", "orders.sql")
    e11.replace_once(path, CONFIG, CONFIG_RELOAD)
    if model == "today_price":
        e11.replace_once(path, "where ordered_at >= (select max(ordered_at) from {{ this }})",
                         "where ordered_at >= " + CUTOFF)
    else:
        s = open(path).read()
        a = s.index("    {% if is_incremental() %}\n    select order_id from orders_src, watermark")
        b = s.index("    {% else %}", a)
        s = (s[:a] + "    {% if is_incremental() %}\n    select order_id from orders_src where ordered_at >= "
             + CUTOFF + "\n" + s[b:])
        open(path, "w").write(s)
    add_test(project, "assert_orders_monthly_totals_match.sql")
    return project


def pick(db, day, next_day):
    """An existing order from one day that contains the product whose price changes."""
    c = duckdb.connect(db)
    oid = c.sql(f"select o.id from raw_orders o join raw_items i on i.order_id = o.id "
                f"where o.ordered_at between '{day}' and '{next_day}' and i.sku = 'JAF-002' "
                f"group by 1 order by 1 limit 1").fetchall()[0][0]
    c.close()
    return oid


def late(oid, ts, stamp=L(1)):
    return [e11.order(oid, ts, stamp), e11.items(oid, stamp)]


def correct(oid):
    return [e11.sql(f"update raw_orders set order_total = order_total + 636, subtotal = subtotal + 600, "
                    f"tax_paid = tax_paid + 36, loaded_at = '{L(1)}' where id = '{oid}'")]


def delete(oid):
    return [e11.sql(f"delete from raw_items where order_id = '{oid}'"),
            e11.sql(f"delete from raw_orders where id = '{oid}'")]


def changed_by_reload(before, after):
    c = duckdb.connect()
    c.execute(f"attach '{before}' as b (read_only)")
    c.execute(f"attach '{after}' as a (read_only)")
    row = c.sql("select count(*), coalesce(round(sum(a.subtotal - b.subtotal), 2), 0) "
                "from a.orders a join b.orders b using (order_id) "
                "where round(a.subtotal, 2) is distinct from round(b.subtotal, 2)").fetchall()[0]
    c.close()
    return {"orders": row[0], "subtotal": float(row[1])}


def main():
    tmpl = e14.template()
    recent, old = pick(tmpl, "2017-08-10", "2017-08-11"), pick(tmpl, "2017-05-10", "2017-05-11")
    scenarios = {
        "late_order_inside": late("exp18-a", "2017-08-20 09:00:00"),
        "correction_inside": correct(recent),
        "delete_inside": delete(recent),
        "price_change": [e14.price("2017-09-01 00:00:00", L(1))],
        "late_order_older": late("exp18-b", "2017-05-20 09:00:00"),
        "correction_older": correct(old),
        "delete_older": delete(old),
    }
    results = {"reload": {}, "load_stamps": {}}

    def save():
        json.dump(results, open(os.path.join(OUT, "results.json"), "w"), indent=2, default=str)

    for model in ("today_price", "snapshots"):
        project = reload_project(model)
        base = os.path.join(OUT, f"{model}_base.duckdb")
        shutil.copy(tmpl, base)
        first = e11.dbt(*BUILD, db=base, project=project)
        assert first["returncode"] == 0, first
        results["reload"][model] = {}
        for name, batch in scenarios.items():
            inc, full = (os.path.join(OUT, f"{model}_{name}_{x}.duckdb") for x in ("inc", "full"))
            shutil.copy(base, inc)
            e11.apply(inc, batch)
            build = e11.dbt(*BUILD, db=inc, project=project)
            shutil.copy(inc, full)
            assert e11.dbt("run", "--full-refresh", db=full, project=project)["returncode"] == 0
            r = {"rows_differing_from_full_refresh": e11.compare(inc, full)["rows_differing"],
                 "subtotals_changed_by_reload": changed_by_reload(base, inc),
                 "build": build["summary"], "failed": build["failed"]}
            results["reload"][model][name] = r
            save()
            print(model, name, json.dumps(r), flush=True)
            os.remove(inc)
            os.remove(full)

    for name, stamp in (("late_order_good_stamp", L(2)), ("late_order_old_stamp", "2017-09-01 10:00:00")):
        project = e14.make_project(name, "corrected")
        add_test(project, "assert_load_stamps_move_forward.sql")
        db = os.path.join(OUT, f"{name}.duckdb")
        shutil.copy(tmpl, db)
        e11.dbt(*BUILD, db=db, project=project)
        for batch in (e11.B1, late("exp18-c", "2017-09-01 09:00:00", stamp)):
            e11.apply(db, batch)
            build = e11.dbt(*BUILD, db=db, project=project)
        c = duckdb.connect(db, read_only=True)
        found = c.sql("select count(*) from orders where order_id = 'exp18-c'").fetchall()[0][0]
        c.close()
        r = {"order_in_table": bool(found), "build": build["summary"], "failed": build["failed"]}
        results["load_stamps"][name] = r
        save()
        print(name, json.dumps(r), flush=True)
    print("DONE")


if __name__ == "__main__":
    main()
