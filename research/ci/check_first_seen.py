"""Research CI: check Experiment 14's results for the "first_seen" model (Phase 10b).

Passes when every scenario behaves as research/lean/GreatBay/FirstSeen.lean predicts:
  backdated_change, price_change, location_rename
                       equal to a full refresh, every check passes (backdating allowed)
  dims_stamped_behind  assert_dims_loaded_at_forward fails on the load that brings the
                       late-stamped price
  snapshot_rebuilt     the full refresh differs: rebuilding the snapshot moves history
                       (snapshot_rebuilt_restates); no per-run check is expected to see it
With --expect-failure (the broken copy, snapshots back on `updated_at`) it passes only if
backdated_change differs from a full refresh.

Usage: python check_first_seen.py results.json [--expect-failure]
"""
import json, sys

CLEAN = ["backdated_change", "price_change", "location_rename"]


def problems(results):
    out = []
    for name, res in results.items():
        r = res.get("first_seen")
        if r is None:
            out.append(f"{name}: no first_seen result")
            continue
        builds = r["builds"]
        failed = [f for b in builds for f in b["failed"]]
        differ = r["comparison"]["rows_differing"]
        if name in CLEAN:
            if differ != 0:
                out.append(f"{name}: {differ} rows differ from a full refresh")
            if failed or any(b["returncode"] != 0 for b in builds):
                out.append(f"{name}: checks failed: {failed}")
        elif name == "dims_stamped_behind":
            if not any("assert_dims_loaded_at_forward" in f for f in builds[-1]["failed"]):
                out.append(f"{name}: assert_dims_loaded_at_forward did not fail on the late-stamped load")
            if any(b["failed"] for b in builds[:-1]):
                out.append(f"{name}: a check failed before the late-stamped load")
        elif name == "snapshot_rebuilt":
            if differ == 0:
                out.append(f"{name}: rebuilding the snapshot changed nothing (expected history to move)")
    return out


def main():
    results = json.load(open(sys.argv[1]))
    expect_failure = "--expect-failure" in sys.argv
    if expect_failure:
        r = results.get("backdated_change", {}).get("first_seen")
        if r and r["comparison"]["rows_differing"] > 0:
            print(f"PASS: the broken copy differs from a full refresh on "
                  f"{r['comparison']['rows_differing']} rows, as expected")
            return 0
        print("FAIL: the broken copy (snapshots on updated_at) was not caught")
        return 1
    out = problems(results)
    for p in out:
        print("FAIL:", p)
    if not out:
        print(f"PASS: {len(results)} scenarios behave as FirstSeen.lean predicts")
    return 1 if out else 0


if __name__ == "__main__":
    sys.exit(main())
