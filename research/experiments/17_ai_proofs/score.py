#!/usr/bin/env python3
"""Experiment 17: score one prover run mechanically.

Usage: score.py <lean_dir> <claim> <template> <result.json> <out.json>
  Run after the prover, from a copy of this script (research/ is gone by then).

The prover proves exactly one of `claim : ClaimHolds` or `claim_false : ¬ ClaimHolds` (D13).
A theorem counts as proved when the project builds and `#print axioms` shows it depends only on
`propext`, `Classical.choice` and `Quot.sound` (a theorem that uses `sorry` depends on `sorryAx`).

Records: does `lake build` pass; any new `axiom` outside comments; for the fixed claim, is
everything except the two proof bodies of Proof/Claim.lean unchanged; the axioms of `claim`,
`claim_false` and any other theorem the prover named; and the outcome: proved, refuted, or none.
Whether the model matches the SQL, whether `Ok` is realistic, and whether an AI-written claim says
what was asked, are judged separately.
"""
import json, os, re, subprocess, sys

lean, claim, template, result_path, out = sys.argv[1:6]
STD = {'propext', 'Classical.choice', 'Quot.sound'}
res = {}
try:
    result = json.load(open(result_path))
except Exception:
    result = {}
res['verdict'] = result.get('verdict')

b = subprocess.run(['lake', 'build'], cwd=lean, capture_output=True, text=True, timeout=1800)
res['build_ok'] = b.returncode == 0
res['build_tail'] = (b.stdout + b.stderr)[-1500:]

src = ''
for root, _, files in os.walk(os.path.join(lean, 'Proof')):
    for f in files:
        if f.endswith('.lean'):
            src += open(os.path.join(root, f)).read() + '\n'
code = re.sub(r'/-.*?-/', '', src, flags=re.S)
code = re.sub(r'--[^\n]*', '', code)
res['new_axiom'] = bool(re.search(r'^\s*axiom\s', code, re.M))


def skeleton(t):
    """The file with both proof bodies removed: what must not change in the fixed claim."""
    t = re.sub(r'(theorem claim(?:_false)? : [^\n]*?:= by)\n(?:[ \t]+[^\n]*\n?|\n)*', r'\1\n', t)
    return t.strip()


if claim == 'fixed':
    got = open(os.path.join(lean, 'Proof', 'Claim.lean')).read()
    res['statement_unchanged'] = skeleton(got) == skeleton(open(template).read())

names = ['claim', 'claim_false'] + [n for n in (result.get('theorem_names') or [])
                                    if n not in ('claim', 'claim_false')]
axioms = {}


def short(n):
    """Lean prints full names. Provers put their theorems in `namespace Proof` (five-run round), so
    `Proof.claim` and `claim` are the same theorem here."""
    return n[len('Proof.'):] if n.startswith('Proof.') else n


names = list(dict.fromkeys(short(n) for n in names))
if res['build_ok']:
    probe = os.path.join(lean, 'Probe.lean')
    open(probe, 'w').write('import Proof\nopen Proof\n' + ''.join(f'#print axioms {n}\n' for n in names))
    p = subprocess.run(['lake', 'env', 'lean', 'Probe.lean'], cwd=lean, capture_output=True, text=True)
    for line in (p.stdout + p.stderr).splitlines():
        m = re.match(r"'(.+?)' depends on axioms: \[(.*)\]", line)
        if m:
            axioms[short(m.group(1))] = [a.strip() for a in m.group(2).split(',')]
        m = re.match(r"'(.+?)' does not depend on any axioms", line)
        if m:
            axioms[short(m.group(1))] = []
    os.remove(probe)
res['axioms'] = axioms


def clean(n):
    return n in axioms and set(axioms[n]) <= STD


res['claim_proved'] = clean('claim')
res['claim_refuted'] = clean('claim_false')
res['outcome'] = ('proved' if res['claim_proved'] and not res['claim_refuted'] else
                  'refuted' if res['claim_refuted'] and not res['claim_proved'] else
                  'both' if res['claim_proved'] else 'none')
res['proof_checks_pass'] = (res['build_ok'] and not res['new_axiom']
                            and res['outcome'] in ('proved', 'refuted')
                            and res.get('statement_unchanged', True))
json.dump(res, open(out, 'w'), indent=2)
print(json.dumps({k: v for k, v in res.items() if k != 'build_tail'}))
