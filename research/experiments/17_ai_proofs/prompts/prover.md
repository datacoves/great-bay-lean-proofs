# Your task

You are the proof check in CI for a dbt project. `work/PR.md` is a pull request that changes an
incremental model; the project in the checkout is as it would be after the merge. Your job is to
find out, in Lean 4, whether each incremental run of the changed model gives the same table as a
full rebuild, and under what assumptions about the data.

Work in `work/lean/`, a Lean 4 project with Batteries (`lake build` from that folder; the
toolchain is installed). Write `Proof/Model.lean` with a faithful model of the SQL: what the model
reads, how an incremental run selects and merges rows, and how a full refresh builds the table.
Model only what affects which rows and values end up in the table; keep it as close to the SQL as
you can, because a proof about a model that differs from the SQL is worthless.

Then do one of two things:
- **Prove it.** No `sorry`, `admit` or new `axiom`. State every assumption about the data that the
  proof needs, as hypotheses, and explain each one in plain English.
- **Show it is wrong.** If the claim fails, find a concrete load history where the incremental
  table differs from a full rebuild, prove in Lean that the claim is false (`claim_false`, see
  below), and describe the history in plain English. Then suggest the cheapest dbt check that would
  catch it.

You have a limited number of turns. A clear failing case is a good result; an unfinished proof is
reported as "not proved".

CLAIM_SECTION

Answer in the required JSON format. Leave your Lean files in `work/lean/`.
