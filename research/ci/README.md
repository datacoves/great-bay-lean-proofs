# Research CI (Phase 6)

Workflow: `.github/workflows/research-ci.yml`. It runs on pushes to `main` and on pull requests into it.

| Job | Checks | Must fail on |
|---|---|---|
| Lean proofs (real) | `lake build`; no `sorry`, `admit` or `axiom` in the sources; every theorem in `Axioms.lean` uses only `propext`, `Classical.choice`, `Quot.sound` | — |
| Lean proofs (broken) | Same script, after replacing the proof of `f8_stuck` with `sorry` | Passes only if the check **rejects** it |
| dbt vs Lean model | Experiment 05 with 10 random histories and the 3 edge cases, both filters; every run must agree | — |
| dbt vs Lean model (broken) | Experiment 05 edge cases on a copy where the filter's `>=` is changed to `>` | Passes only if a disagreement is **found** |
| Duplicates and load stamps (Experiment 13) | The five Experiment 13 scenarios on the dedup model: three equal a full refresh with every check passing; the conflicting-versions and load-stamp tests fail where they should (`check_dedup.py`) | — |
| Duplicates and load stamps (broken) | `dup_same_load` with the `qualify` line removed | Passes only if the check **fails** |
| Backdated changes, first-seen snapshots (Experiment 14) | The five Experiment 14 scenarios on the first-seen model: backdated, on-time and rename changes equal a full refresh with every check passing; a dimension stamped behind fails `assert_dims_loaded_at_forward`; a rebuilt snapshot moves history (`check_first_seen.py`) | — |
| Backdated changes (broken) | `backdated_change` with the snapshots back on `updated_at` | Passes only if the table **differs** from a full refresh |
| Adjustments and closed periods (Experiment 15) | The three Experiment 15 scenarios: an adjustment after close passes every check and leaves August unchanged; a late change to a closed period fails `assert_closed_periods_unchanged`; a hard delete with no marker passes per-run checks and fails `assert_settling_periods_match_source` (`check_settle.py`) | — |
| Adjustments and closed periods (broken) | `late_change_after_close` with the closed-period check removed | Passes only if the late change goes **unflagged** |
| Item refunds and edits (Experiment 16) | The four Experiment 16 scenarios on the items model: a refund and an edit equal a full refresh with every check passing and the refunded item dropped; an unstamped edit and a hard-deleted item differ, as the proof says they must (`check_items.py`) | — |
| Item refunds and edits (broken) | `item_refunded` with the status filter removed | Passes only if the refunded item is **still counted** |

Scripts:
- `check_proofs.sh` checks the proofs (run from `research/lean`). `MUTATE=sorry` injects the fault.
- `check_conformance.py` reads an Experiment 05 `results.json` and fails on any disagreement. `--expect-disagreement` inverts it.
- `check_dedup.py` reads an Experiment 13 `results.json` and fails when a scenario does not behave as predicted. `--expect-failure` inverts it.
- `check_first_seen.py` reads an Experiment 14 `results.json` and fails when a scenario does not behave as `FirstSeen.lean` predicts. `--expect-failure` passes only if `backdated_change` differs from a full refresh.
- `check_settle.py` reads an Experiment 15 `results.json` and fails when a scenario does not behave as `Settle.lean` and D11 predict. `--expect-failure` passes only if the late change goes unflagged.
- `check_items.py` reads an Experiment 16 `results.json` and fails when a scenario does not behave as `Items.lean` predicts. `--expect-failure` passes only if the refunded item is still counted.

Lean 4.15.0 is downloaded from the GitHub release, as in the sandbox. Batteries comes from GitHub through `lake`. Python packages are pinned in `requirements.txt`.

## Tested in the sandbox before committing

- Proofs check: passes on the real proofs. On the `sorry` copy it fails for two reasons: `sorry` is found in the source, and `sorryAx` is reported as an axiom.
- Conformance: 40 of 40 runs agree on the real model (2 random histories plus the edge cases, both filters). On the `>` copy, 2 runs disagree: the order exactly 3 days behind the watermark is dropped by dbt and kept by the model.


## Why the broken conformance copy runs only the edge cases

On the `>` copy, 20 random histories with the lookback caught nothing, and 20 with the original filter caught it 4 times (F11, `evidence/`). The edge case with an order exactly on the 3-day boundary catches it every time, so CI uses that and does not depend on random luck.

