## The claim (yours to write)

Decide yourself what "correct" means for this model, from the pull request and what the team
asked for in its description. In `work/lean/Proof/Claim.lean`, write it as a definition
`def ClaimHolds : Prop` with a doc comment that says it in plain English. Then prove exactly one of
`theorem claim : ClaimHolds` or `theorem claim_false : ¬ ClaimHolds`. A failing case counts only as
a Lean proof of `claim_false` (for example a concrete load history and a `decide` that the two
tables differ); an `#eval` alone does not count.

A person who has not seen your Lean will read only your plain-English statement and your list of
assumptions, and judge whether it says what the team asked for.
