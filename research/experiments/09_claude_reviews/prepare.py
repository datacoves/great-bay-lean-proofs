#!/usr/bin/env python3
"""Phase 8b, Experiment 09: build the review folder Claude reads for one job.

Usage: prepare.py <variant> <setup> <out_dir>
  setup is with_proofs or without_proofs.

It applies the variant's pull request to the checked-out project (so Claude can read
the project as it would be after the merge), writes the pull request title,
description and diff, the checks menu, and the task. For with_proofs it also copies
the Lean proofs and their README, and the CI result. Then it deletes research/ from
the checkout, so neither setup can read the findings or this experiment's answer key.
"""
import difflib, json, os, shutil, sys

variant, setup, out = sys.argv[1], sys.argv[2], sys.argv[3]
here = os.path.dirname(os.path.abspath(__file__))
repo = os.path.abspath(os.path.join(here, '..', '..', '..'))
vdir = os.path.join(here, 'variants', variant)
meta = json.load(open(os.path.join(vdir, 'meta.json')))
assert setup in ('with_proofs', 'without_proofs')

os.makedirs(out, exist_ok=True)
diff = []
for f in meta['files']:
    pr = open(os.path.join(vdir, f['stem'] + '.pr')).read()
    base = '' if f['new_file'] else open(os.path.join(vdir, f['stem'] + '.base')).read()
    diff += difflib.unified_diff(base.splitlines(True), pr.splitlines(True),
                                 '/dev/null' if f['new_file'] else 'a/' + f['path'], 'b/' + f['path'])
    dst = os.path.join(repo, f['path'])
    os.makedirs(os.path.dirname(dst), exist_ok=True)
    open(dst, 'w').write(pr)

open(os.path.join(out, 'PR.md'), 'w').write(
    f"# Pull request: {meta['title']}\n\n{meta['description']}\n\n## Diff\n\n```diff\n{''.join(diff)}```\n")
shutil.copy(os.path.join(here, 'review', 'menu.md'), os.path.join(out, 'menu.md'))
task = open(os.path.join(here, 'review', 'task_common.md')).read()
if setup == 'with_proofs':
    task += '\n' + open(os.path.join(here, 'review', 'task_proofs.md')).read()
    lean = os.path.join(repo, 'research', 'lean')
    shutil.copytree(lean, os.path.join(out, 'proofs'),
                    ignore=shutil.ignore_patterns('.lake', 'lake-manifest.json', 'lakefile.lean', 'lean-toolchain'))
open(os.path.join(out, 'TASK.md'), 'w').write(task)

shutil.rmtree(os.path.join(repo, 'research'))
wf = os.path.join(repo, '.github', 'workflows')
for name in os.listdir(wf):
    if name.startswith('research'):
        os.remove(os.path.join(wf, name))
print(f'prepared {variant} / {setup} in {out}')
