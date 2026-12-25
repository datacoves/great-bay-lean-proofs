"""Research CI: check Experiment 15's results (Phase 10b, second half).

Passes when every scenario behaves as research/lean/GreatBay/Settle.lean and D11 predict:
  adjustment_after_close   every check passes, the table equals a full refresh, August's
                           revenue equals its orders total at close, September carries the
                           adjustment
  late_change_after_close  assert_closed_periods_unchanged fails on the load with the change
  missed_delete_marker     per-run checks pass on the load with the delete;
                           assert_settling_periods_match_source fails once August is settling
With --expect-failure (the broken copy, closed-period check removed) it passes only if
late_change_after_close goes unflagged.

Usage: python check_settle.py results.json [--expect-failure]
"""
import json, sys


def failed(build):
    return build["failed"]


def problems(results):
    out = []
    for name, res in results.items():
        r = res["settle"]
        b = r["builds"]
        if name == "adjustment_after_close":
            if any(failed(x) for x in b) or r["comparison"]["rows_differing"]:
                out.append(f"{name}: checks failed or differs from a full refresh")
            close = r["revenue"]["period_close"][0]
            rev = {row[0]: row for row in r["revenue"]["revenue_by_month"]}
            aug, sep = rev.get("2017-08-01"), rev.get("2017-09-01")
            if not aug or round(aug[3], 2) != round(close[3], 2):
                out.append(f"{name}: August revenue {aug} differs from its total at close {close}")
            if not sep or round(sep[2], 2) != 6.36:
                out.append(f"{name}: September does not carry the 6.36 adjustment: {sep}")
        elif name == "late_change_after_close":
            if not any("assert_closed_periods_unchanged" in f for f in failed(b[-1])):
                out.append(f"{name}: the closed-period check did not fail on the late change")
        elif name == "missed_delete_marker":
            if failed(b[0]):
                out.append(f"{name}: a per-run check failed on the delete (expected none to see it)")
            if not any("assert_settling_periods_match_source" in f for f in failed(b[-1])):
                out.append(f"{name}: the settle check did not catch the missing order")
    return out


def main():
    results = json.load(open(sys.argv[1]))
    if "--expect-failure" in sys.argv:
        b = results["late_change_after_close"]["settle"]["builds"]
        if any("assert_closed_periods_unchanged" in f for f in b[-1]["failed"]):
            print("FAIL: the broken copy still flagged the late change")
            return 1
        print("PASS: with the check removed, the late change to a closed period goes unflagged")
        return 0
    out = problems(results)
    for p in out:
        print("FAIL:", p)
    if not out:
        print(f"PASS: {len(results)} scenarios behave as Settle.lean and D11 predict")
    return 1 if out else 0


if __name__ == "__main__":
    sys.exit(main())
