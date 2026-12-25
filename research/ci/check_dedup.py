"""Research CI: check Experiment 13's results for the "dedup" model (Phase 10a).

Passes when every scenario behaves as research/lean/GreatBay/Dedup.lean and the checks
predict:
  dup_same_load, dup_replayed, correction_appended  equal to a full refresh, every check passes
  conflicting_tie   assert_raw_orders_no_conflicting_versions fails on every run after the load
  stamp_behind      assert_loaded_at_forward fails on the run that brings the late-stamped order
With --expect-failure (the broken copy, dedup line removed) it passes only if the check fails.

Usage: python check_dedup.py results.json [--expect-failure]
"""
import json, sys

CLEAN = ["dup_same_load", "dup_replayed", "correction_appended"]


def problems(results):
    out = []
    for name, res in results.items():
        r = res.get("dedup")
        if r is None:
            out.append(f"{name}: no dedup result")
            continue
        builds = r["builds"]
        failed = [f for b in builds for f in b["failed"]]
        if name in CLEAN:
            if r["comparison"]["rows_differing"] != 0:
                out.append(f"{name}: {r['comparison']['rows_differing']} rows differ from a full refresh")
            if failed or any(b["returncode"] != 0 for b in builds):
                out.append(f"{name}: checks failed: {failed}")
            if r["incremental_rows"] != r["incremental_distinct_orders"]:
                out.append(f"{name}: more rows than orders")
        elif name == "conflicting_tie":
            if not all(any("assert_raw_orders_no_conflicting_versions" in f for f in b["failed"]) for b in builds):
                out.append(f"{name}: the conflicting-versions test did not fail on every run")
        elif name == "stamp_behind":
            if not any("assert_loaded_at_forward" in f for f in builds[-1]["failed"]):
                out.append(f"{name}: assert_loaded_at_forward did not fail on the late-stamped load")
            if any(b["failed"] for b in builds[:-1]):
                out.append(f"{name}: a check failed before the late-stamped load")
    return out


def main():
    results = json.load(open(sys.argv[1]))
    expect_failure = "--expect-failure" in sys.argv
    found = problems(results)
    for p in found:
        print(("expected: " if expect_failure else "FAIL: ") + p)
    if expect_failure:
        if found:
            print("PASS: the broken copy was caught")
            return 0
        print("FAIL: the broken copy passed")
        return 1
    if found:
        return 1
    print(f"PASS: {len(results)} scenarios as predicted")
    return 0


if __name__ == "__main__":
    sys.exit(main())
