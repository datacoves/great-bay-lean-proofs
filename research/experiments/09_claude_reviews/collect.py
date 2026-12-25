#!/usr/bin/env python3
"""Phase 8b, Experiment 09: collect every review into one file and print it.

Usage: collect.py <artifacts_dir> <out_json>
Each artifact folder holds review.json (Claude's structured output, possibly empty),
meta.json (variant, setup, run) and execution.json (the Claude Code transcript).
The model that answered is read from the transcript, to confirm the pin.
"""
import glob, json, os, sys

src, out = sys.argv[1], sys.argv[2]
rows = []
for d in sorted(glob.glob(os.path.join(src, '*'))):
    meta = json.load(open(os.path.join(d, 'meta.json')))
    raw = open(os.path.join(d, 'review.json')).read().strip() if os.path.exists(os.path.join(d, 'review.json')) else ''
    try:
        review = json.loads(raw) if raw else None
    except json.JSONDecodeError:
        review = {'unparsed': raw[:2000]}
    models, cost, turns = set(), None, None
    ex = os.path.join(d, 'execution.json')
    if os.path.exists(ex):
        try:
            for m in json.load(open(ex)):
                if isinstance(m, dict):
                    msg = m.get('message') or {}
                    if isinstance(msg, dict) and msg.get('model'):
                        models.add(msg['model'])
                    if m.get('model'):
                        models.add(m['model'])
                    if m.get('type') == 'result':
                        cost, turns = m.get('total_cost_usd'), m.get('num_turns')
        except Exception as e:  # keep going; the review itself matters most
            models.add(f'unreadable transcript: {e}')
    rows.append({**meta, 'models': sorted(models), 'turns': turns, 'cost_usd_equiv': cost, 'review': review})

json.dump(rows, open(out, 'w'), indent=1)
print('===REVIEWS_JSON_BEGIN===')
print(json.dumps(rows, separators=(',', ':')))
print('===REVIEWS_JSON_END===')
print(f'{len(rows)} reviews')
for r in rows:
    rv = r['review'] or {}
    print(f"{r['variant']:22} {r['setup']:15} run {r['run']}  model={','.join(r['models']) or '?'}  "
          f"cover={rv.get('proofs_cover_change','-')}  risks={len(rv.get('risks', []))}  checks={len(rv.get('checks', []))}")
