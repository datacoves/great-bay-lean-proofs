# Great Bay: Lean proofs for incremental dbt models

An incremental dbt model can drift from a full rebuild while every test stays green. This repository reproduces that on a demo project, Great Bay, then uses [Lean](https://lean-lang.org/) proofs to list exactly what the model assumes about its data, and turns each assumption into a cheap check.

You don't need to know Lean to use the results. The checks are ordinary SQL and dbt tests.

## Main results

| Result | Where |
|---|---|
| Eight scenarios leave the original `orders` model different from a full rebuild, with 29 of 29 tests passing each time. The corrected model matches on all eight. | [Experiment 11](research/experiments/11_corrected/README.md) |
| One incremental run equals a full rebuild if and only if every new or changed row passes the filter. | [F9](research/FINDINGS.md), [`Incremental.lean`](research/lean/GreatBay/Incremental.lean) |
| An independent reviewer found four of the proof's five assumptions false in real projects. | [Review](research/REVIEW.md) |
| Two cheap checks caught all 129 wrong runs in one experiment. A row hash caught 97 of 97 in another, including two cases the cheap checks miss. | [Experiment 08](research/experiments/08_cheap_checks/README.md), [Experiment 12](research/experiments/12_row_hash/README.md) |
| Backdated changes, late corrections, refunds and duplicates, each handled and tested. | Experiments [13](research/experiments/13_dedup/README.md), [14](research/experiments/14_first_seen/README.md), [15](research/experiments/15_settle/README.md), [16](research/experiments/16_items/README.md) |
| AI writing the proofs with nobody steering: 30 of 30 attempts ended in a checked result, and a person still rejected 2 of the 18 claims it wrote. | [Experiment 17](research/experiments/17_ai_proofs/README.md) |
| Freezing old orders and reloading the last 60 days matches a full rebuild inside the window. Without price history, it reprices past orders. | [Experiment 18](research/experiments/18_freeze_and_reload/README.md) |

Start with [the findings](research/FINDINGS.md), [the recommendations](research/RECOMMENDATIONS.md) or [the decisions](research/DECISIONS.md).

## Check the proofs

Install [Lean](https://lean-lang.org/) (the version is pinned in `research/lean/lean-toolchain`), then:

```
cd research/lean
../ci/check_proofs.sh
```

## Rerun an experiment

Python 3.12, from the repository root:

```
python -m venv venv && source venv/bin/activate
pip install -r requirements.txt
cd transform
export DBT_PROFILES_DIR=. DBT_SCHEMA=main
dbt deps
python ../research/experiments/11_corrected/run.py price_change
```

Everything runs locally on DuckDB. `.github/workflows/research-ci.yml` runs the proofs and Experiments 05 and 13 to 16, each with a deliberately broken copy that must fail.

## Limits

- One demo project with synthetic data, tested on DuckDB only.
- The proofs are about a Lean model of the SQL. That dbt matches the model is tested, not proved.
- The fixes in Experiments 13 to 16 were tested on separate copies of the corrected model. They are not merged into one project.
- The experiments' numbers for AI reviews and AI-written proofs have one scorer and one judge, both on the project's side.

## How this was made

The Lean code, the experiments and most of the write-ups were produced by Atlas, an AI assistant, directed by people at Datacoves. The work was done in a private repository and published here with fresh history, so pull request, commit and CI run numbers in the files point to that repository. People are named by role.

The dbt project and its sample data are adapted from dbt Labs' [jaffle-shop](https://github.com/dbt-labs/jaffle-shop).
