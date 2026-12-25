"""Counts the conformance runs where the incremental table differs from a full refresh.

For each history input written by conform_joins.py (output/conformance/*.in), the Lean
reference is run on the whole history (the incremental tables) and on each snapshot alone
(its first result is `build`, the full refresh). Shows that the agreement in
evidence/conformance.json covers runs where the table is wrong, not only runs where it is right.
Run after conform_joins.py:  python stale_count.py
"""
import glob, os, subprocess

HERE = os.path.dirname(os.path.abspath(__file__))
CONFORM = os.path.join(HERE, "..", "..", "lean", ".lake", "build", "bin", "conformJ")
TMP = os.path.join(HERE, "output", "conformance", "_one.in")


def tables(txt):
    open(TMP, "w").write(txt)
    out = subprocess.run([CONFORM, TMP], capture_output=True, text=True, check=True).stdout
    ts = []
    for line in out.splitlines():
        if line.startswith("R "):
            ts.append([])
        else:
            ts[-1].append(line)
    return ts


files = sorted(glob.glob(os.path.join(HERE, "output", "conformance", "*_*.in")))
files = [f for f in files if not f.endswith("_one.in")]
runs = stale = hist = 0
for f in files:
    txt = open(f).read()
    L, rest = txt.split("\n", 1)
    snaps = ["S" + x for x in rest.split("S")[1:]]
    inc = tables(txt)
    h = False
    for k, snap in enumerate(snaps):
        runs += 1
        if sorted(tables(L + "\n" + snap)[0]) != sorted(inc[k]):
            stale += 1
            h = True
    hist += h
print(f"{runs} runs; {stale} where the incremental table differs from a full refresh; "
      f"{hist} of {len(files)} histories have at least one such run")
