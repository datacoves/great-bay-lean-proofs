#!/usr/bin/env bash
# Research CI: check the Lean proofs.
# Fails if the build fails, if a source file contains sorry/admit/axiom, or if any
# theorem depends on an axiom other than Lean's standard three.
# Run from research/lean. With MUTATE=sorry it first replaces one proof with
# `sorry`, to show this check fails when a proof is missing.
set -euo pipefail

if [ "${MUTATE:-}" = "sorry" ]; then
  python3 - <<'EOF'
p = "GreatBay/Incremental.lean"
s = open(p).read()
a = "theorem f8_stuck (L : Nat) (src : Table) : incRun L [] src = [] := by\n  simp [incRun, runWith, upsert, maxT, passes]"
assert s.count(a) == 1, "mutation anchor not found"
open(p, "w").write(s.replace(a, "theorem f8_stuck (L : Nat) (src : Table) : incRun L [] src = [] := by\n  sorry"))
print("mutation: f8_stuck proof replaced by sorry")
EOF
fi

lake build 2>&1 | tee /tmp/lake_build.log
status=0

# Lean accepts `sorry` with a warning, so search the sources as well.
if grep -nE '\b(sorry|admit)\b|^axiom ' GreatBay/*.lean Main.lean; then
  echo "FAIL: sorry, admit or axiom in the sources"; status=1
fi

lake env lean Axioms.lean 2>&1 | tee /tmp/axioms.log
bad=$(grep -o "depends on axioms: \[.*\]" /tmp/axioms.log \
      | sed 's/.*\[\(.*\)\]/\1/' | tr ',' '\n' | tr -d ' ' \
      | grep -vxE 'propext|Classical\.choice|Quot\.sound' || true)
if [ -n "$bad" ]; then
  echo "FAIL: non-standard axioms: $bad"; status=1
fi
if [ "$(grep -cE 'depends on axioms|does not depend on any axioms' /tmp/axioms.log)" -ne "$(grep -c '^#print axioms' Axioms.lean)" ]; then
  echo "FAIL: not every listed theorem reported its axioms"; status=1
fi

[ $status -eq 0 ] && echo "PASS: proofs check, standard axioms only"
exit $status
