"""Research CI: read Experiment 05 results and fail unless dbt and Lean agree.

usage: python check_conformance.py <results.json> [--expect-disagreement]

With --expect-disagreement the check is inverted: it passes only if at least one
run disagrees. CI uses that on a deliberately broken copy of the dbt model, to
show the conformance check would catch a regression.
"""
import json, sys

path = sys.argv[1]
expect_dis = "--expect-disagreement" in sys.argv[2:]
r = json.load(open(path))
runs = [(s, c, x) for s, res in r["scenarios"].items() for c, v in res.items() for x in v["runs"]]
bad = [(s, c, x["run"], x["dbt_only"], x["lean_only"]) for s, c, x in runs if not x["agree"]]
print(f"mutation={r.get('mutation')} runs={len(runs)} disagreeing={len(bad)}")
for b in bad[:10]:
    print("  disagreement:", b)
if not runs:
    sys.exit("FAIL: no runs compared")
if expect_dis:
    if bad:
        print("PASS: the broken model was caught")
        sys.exit(0)
    sys.exit("FAIL: the broken model was not caught")
if bad:
    sys.exit("FAIL: dbt and the Lean model disagree")
print("PASS: dbt and the Lean model agree on every run")
