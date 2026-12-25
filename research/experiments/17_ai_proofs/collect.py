#!/usr/bin/env python3
"""Experiment 17: gather every run's output into one results.json and print a summary.

Usage: collect.py <artifacts_dir> <out.json>
"""
import json, os, sys

root, out = sys.argv[1], sys.argv[2]


def load(p):
    try:
        return json.load(open(p))
    except Exception:
        return None


results = {}
for name in sorted(os.listdir(root)):
    d = os.path.join(root, name)
    if not os.path.isdir(d):
        continue
    r = results.setdefault(name, {})
    patch = os.path.join(d, 'author.patch')
    if os.path.exists(patch):
        r['author_patch_lines'] = sum(1 for _ in open(patch))
    for f in ('review', 'prover', 'score'):
        v = load(os.path.join(d, f + '.json'))
        if v is not None:
            r[f] = v
json.dump(results, open(out, 'w'), indent=2)

for name, r in results.items():
    line = [name]
    if 'review' in r:
        line.append(f"proof_needed={r['review'].get('proof_needed')}")
    if 'prover' in r:
        line.append(f"verdict={r['prover'].get('verdict')}")
    if 'score' in r:
        line.append(f"outcome={r['score'].get('outcome')}  checks_pass={r['score'].get('proof_checks_pass')}")
    print('  '.join(line))



# Per-cell tallies for the five-run round.
from collections import Counter, defaultdict
tally = defaultdict(Counter)
for name, r in results.items():
    parts = name.split('__')
    if 'review' in r:
        tally[(parts[0], 'review')]['proof_needed' if r['review'].get('proof_needed') else 'not_needed'] += 1
    if 'score' in r and len(parts) == 3:
        sc = r['score']
        tally[(parts[0], parts[1])][sc.get('outcome') if sc.get('proof_checks_pass') else 'fails_checks'] += 1
print('\nTallies:')
for k in sorted(tally):
    print(' ', k[0], k[1], dict(tally[k]))

