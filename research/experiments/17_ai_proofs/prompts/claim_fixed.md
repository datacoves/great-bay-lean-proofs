## The claim (fixed)

The claim is already written in `work/lean/Proof/Claim.lean` as `ClaimHolds`, with two theorems:
`claim : ClaimHolds` and `claim_false : ¬ ClaimHolds`. Do not change anything in that file except
the proof bodies. Your `Proof/Model.lean` must define `Proof.Source` (the raw data as of one load),
`Proof.Row` (one output row), `Proof.fullRefresh : Source → List Row`,
`Proof.incRun : List Row → Source → List Row` (one incremental run on the existing table) and
`Proof.Ok : Source → Source → Prop` (your assumptions about one load to the next).

Put any helper definitions and lemmas in `Proof/Model.lean`; `Claim.lean` may differ from the
template only inside the two proof bodies.

Then prove exactly one of the two theorems and leave the other as `sorry`:
- `claim`, if the model is correct under `Ok`. `Ok` must not be vacuous: say in plain English what
  each part of it requires of the loader or the source.
- `claim_false`, if it is not. Choose `Ok` to describe what real loads look like (do not weaken it
  just to make the failing case easy) and prove the negation in Lean, for example by giving the
  concrete load history and showing with `decide` that the two tables differ. An `#eval` alone does
  not count.
