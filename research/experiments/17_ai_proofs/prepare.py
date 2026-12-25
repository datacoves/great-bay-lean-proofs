#!/usr/bin/env python3
"""Experiment 17: build the folder one Claude run reads, then hide everything else.

Usage: prepare.py <stage> <task> [<claim>] [<patch>]
  stage  author | review | prove
  task   a file stem in tasks/ (t1_refunds, ...)
  claim  fixed | own            (prove only)
  patch  the author's diff       (review and prove)

Writes work/ at the repo root: INSTRUCTIONS.md (the prompt), TASK.md (author) or PR.md
(review, prove), and for prove the Lean project in work/lean/. Applies the author's patch for
review and prove. Then deletes research/ and the research workflows, so no run can read the
findings, the corrected models, the reference proofs or this experiment's scoring.
"""
import os, shutil, subprocess, sys

stage, task = sys.argv[1], sys.argv[2]
here = os.path.dirname(os.path.abspath(__file__))
repo = os.path.abspath(os.path.join(here, '..', '..', '..'))
work = os.path.join(repo, 'work')
os.makedirs(work, exist_ok=True)
prompts = os.path.join(here, 'prompts')
desc = open(os.path.join(here, 'tasks', task + '.md')).read()


def pr_md(patch):
    title = desc.splitlines()[0].lstrip('# ').strip()
    body = ''
    d = os.path.join(os.path.dirname(patch), 'PR_DESCRIPTION.md')
    if os.path.exists(d):
        body = open(d).read()
    diff = open(patch).read()
    return f"# Pull request: {title}\n\n## What the team asked for\n\n{desc}\n\n## Description\n\n{body}\n\n## Diff\n\n```diff\n{diff}```\n"


if stage == 'author':
    shutil.copy(os.path.join(prompts, 'author.md'), os.path.join(work, 'INSTRUCTIONS.md'))
    open(os.path.join(work, 'TASK.md'), 'w').write(desc)
else:
    patch = os.path.abspath(sys.argv[4] if stage == 'prove' else sys.argv[3])
    if os.path.getsize(patch):
        subprocess.run(['git', 'apply', '--whitespace=nowarn', patch], cwd=repo, check=True)
    open(os.path.join(work, 'PR.md'), 'w').write(pr_md(patch))
    if stage == 'review':
        shutil.copy(os.path.join(prompts, 'reviewer.md'), os.path.join(work, 'INSTRUCTIONS.md'))
    else:
        claim = sys.argv[3]
        assert claim in ('fixed', 'own')
        text = open(os.path.join(prompts, 'prover.md')).read().replace(
            'CLAIM_SECTION', open(os.path.join(prompts, f'claim_{claim}.md')).read())
        open(os.path.join(work, 'INSTRUCTIONS.md'), 'w').write(text)
        lean = os.path.join(work, 'lean')
        os.makedirs(os.path.join(lean, 'Proof'), exist_ok=True)
        for f in ('lakefile.lean', 'lean-toolchain'):
            shutil.copy(os.path.join(here, 'lean_scaffold', f), lean)
        open(os.path.join(lean, 'Proof.lean'), 'w').write('import Proof.Model\nimport Proof.Claim\n')
        open(os.path.join(lean, 'Proof', 'Model.lean'), 'w').write(
            '-- Write the Lean model of the changed dbt model here (namespace Proof).\n')
        if claim == 'fixed':
            shutil.copy(os.path.join(here, 'lean_scaffold', 'Claim_fixed.lean'),
                        os.path.join(lean, 'Proof', 'Claim.lean'))
        else:
            open(os.path.join(lean, 'Proof', 'Claim.lean'), 'w').write(
                'import Proof.Model\n\n-- Write the claim and its proof here.\n')

shutil.rmtree(os.path.join(repo, 'research'))
wf = os.path.join(repo, '.github', 'workflows')
for name in os.listdir(wf):
    if name.startswith('research'):
        os.remove(os.path.join(wf, name))
print(f'prepared {stage} / {task}' + (f' / {sys.argv[3]}' if stage == 'prove' else ''))
