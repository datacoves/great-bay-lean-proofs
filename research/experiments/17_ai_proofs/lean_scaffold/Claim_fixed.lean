import Batteries.Data.List.Basic
import Proof.Model

/-!
# The claim (fixed by the experiment, D12, D13)

Everything in this file except the two proof bodies is fixed. The prover writes
`Proof/Model.lean` (`Source`, `Row`, `fullRefresh`, `incRun`, `Ok`) and then replaces exactly one
`sorry`: in `claim` (the model is correct under `Ok`) or in `claim_false` (it is not). The other
stays `sorry`. The scorer rejects any change outside the two proof bodies.
-/

open Proof

/-- Run the model incrementally over a sequence of loads, starting from an empty table. -/
def runAll (tgt : List Row) : List Source → List Row
  | [] => tgt
  | s :: ss => runAll (incRun tgt s) ss

/-- **The claim.** From an empty table, after any sequence of loads in which each consecutive
pair meets the stated assumptions `Ok`, the incremental table holds exactly the rows of a full
refresh of the latest load. -/
def ClaimHolds : Prop :=
  ∀ (s : Source) (ss : List Source), List.Chain Ok s ss →
    ∀ r, r ∈ runAll [] (s :: ss) ↔ r ∈ fullRefresh (ss.getLastD s)

theorem claim : ClaimHolds := by
  sorry

theorem claim_false : ¬ ClaimHolds := by
  sorry
