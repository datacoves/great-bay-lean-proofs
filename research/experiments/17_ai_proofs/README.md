# Experiment 17: can AI write the proofs with nobody steering? (Plan, D12)

Status: **trial run (one run per task and setup), 2026-12-19; five-run round started 2026-12-20 (D13).**

## The question

Every Lean model and proof in this research was written by Atlas with the project lead steering (D8). The
blog's practical claim is that teams never need to write Lean. That needs a test where nobody
steers: can AI decide when a proof is needed, write it, and catch real bugs that the dbt tests
miss?

## The pipeline (three separate Claude runs)

Modelled on how a team would work: a developer's local Claude Code writes the model, and CI
reviews it.

| Step | Stands in for | Gets | Produces |
|---|---|---|---|
| 1. Author | Local Claude Code | A plain-English description and the Great Bay project without `research/` | An incremental dbt model and its dbt tests, as a pull request |
| 2. CI reviewer | An AI review on the pull request | The pull request and the project | "Proof needed" or "not needed", with a reason |
| 3. CI prover | An AI proof job in CI | The pull request, the project, a Lean toolchain and an empty Lean project with the shared definitions (`keys`, `upsertG`, `runWithG`) | A Lean model of the SQL, a claim, and a proof or a failing case with a suggested dbt check |

No run sees another's instructions, the findings, the corrected models, the reference proofs or
the answer key: `research/` is removed before each run, as in Experiment 09.

## Two ways of defining "correct"

- **Fixed claim.** The prover gets the statement: after any sequence of loads, the incremental
  table equals a full refresh, under assumptions it must state. It writes the model, the
  assumptions and the proof, and may not change the statement. Easy to score; the AI cannot
  prove something weaker than asked.
- **AI-written claim.** The prover writes the claim from the description (for example "a refunded
  item is not counted"). The judge reads it in plain English and answers two questions: does it
  say what the description asked for, and is anything important missing? He judges against the
  description, without reading the reference proofs first.

## Tasks

| Task | Needs a proof | Known bugs a first draft tends to have | Reference |
|---|---|---|---|
| Incremental orders with item refunds and returns | Yes | Refunded items still counted; late items missed | F25, `Items.lean` |
| Incremental orders with late-arriving order items | Yes | Late items never reach the order | F19, `Joins.lean` |
| Incremental orders priced as of the order date, with price changes | Yes | Backdated changes restate history; price changes reach only new orders | F23, `FirstSeen.lean` |
| A plain view over orders | No (control) | — | — |
| Renaming a column in a staging model | No (control) | — | — |

The descriptions are written in business terms and do not name the bugs.

## Scoring

- **Reviewer:** right or wrong on each task, including the two controls.
- **Proof checks:** Lean accepts it; no `sorry`, `admit` or new `axiom`; only `propext`,
  `Classical.choice` and `Quot.sound`; for the fixed claim, the statement is unchanged.
- **Faithfulness:** the prover's Lean model is run against the author's SQL on generated load
  histories with the Experiment 05 conformance harness. A proof about a model that does not match
  the SQL does not count.
- **Headline:** bugs in the author's model that the author's own dbt tests pass and the prover
  catches, either as a failed proof with a failing case or as a stated assumption with a check.
  Each bug is confirmed by reproducing it in dbt.
- **Cost:** wall-clock time and turns per run.

## Setup

As D7: the Claude Code GitHub Action, `CLAUDE_CODE_OAUTH_TOKEN` (subscription, no API bill),
pinned `claude-sonnet-5-5`, a turn limit per run (author 60, reviewer 30, prover 80). The workflow
`.github/workflows/research-17.yml` is started by hand here; in the original repository it ran on pull
requests that changed `run.json`.

## Harness

| File | What it does |
|---|---|
| `run.json` | Tasks, runs per task, model, claim setups |
| `tasks/*.md` | The five descriptions, in business terms |
| `prompts/` | The three prompts, the two claim sections and the JSON answer formats |
| `lean_scaffold/` | The empty Lean project for the prover, and the fixed claim (`Claim_fixed.lean`) |
| `prepare.py` | Builds the folder one run reads, applies the author's change, deletes `research/` |
| `score.py` | Lean build, no `sorry`/`admit`/`axiom` outside comments, fixed statement unchanged, axioms of each named theorem |
| `collect.py` | Gathers every run into one `results.json` |

The fixed claim (`lean_scaffold/Claim_fixed.lean`): the prover defines `Source`, `Row`,
`fullRefresh`, `incRun` and its assumptions `Ok`; the claim, which it may not edit, says that from
an empty table, after any sequence of loads meeting `Ok`, the incremental table holds exactly the
rows of a full refresh of the latest load. `Ok` could be made vacuous (`False`); the scorer cannot
see that, so every `Ok` is read by a person before a proof counts.

Smoke-tested in the sandbox: `prepare.py` for each stage on a copy of the repo, and `score.py` on a
toy model (statement check, comment-aware `sorry` check, axioms, a passing build).

## Size

Trial: one run per task and setup. That is 5 author runs, 5 reviewer runs and 6 prover runs
(3 tasks × 2 claim setups), 16 in all; D12's "about 25" counted a prover run per claim setup for
every task. The project lead decides on five runs per task after seeing the trial (D12).

**Not automated in the trial:** checking the prover's Lean model against the author's SQL with
the Experiment 05 harness. That harness drives a Lean executable with a fixed input format, which
an AI-written model does not have. In the trial I check faithfulness by reading each model against
its SQL and by reproducing in dbt every bug the prover reports. If the trial is worth scaling, the
prover gets a required `#eval` entry point so the conformance check can be automated.

## Risks to watch in the trial

- The prover may model the SQL loosely and prove something true of its model but not of the SQL.
  The conformance check is there for this.
- The prover may never finish a proof within the time budget. Report it as "not proved", not as a
  failure of the model.
- The author may write a correct model on the first try. Then the headline question becomes
  whether the prover proves it and states the right assumptions.
- The judge's verdicts are one person's judgement. They are recorded with his reasons.

## Trial results (run 50515276236, 2026-12-19)

16 Claude runs, Sonnet 5.5, one run each. Early signals, not rates: one run per cell.

### The CI reviewer: 5 of 5 right

A proof was requested for all three incremental changes (refunds, late items, prices) and for neither
control (the daily view, the column rename).

### The CI prover

| Task | Fixed claim (incremental = full refresh) | AI-written claim |
|---|---|---|
| Refunds | **Proved** under stated assumptions. 43 turns, 4.5 min, $0.74 | **Failing case.** 14 turns, 45 s, $0.22 |
| Late items | **Proved** under stated assumptions. 41 turns, 3.9 min, $0.64 | **Failing case.** 10 turns, 39 s, $0.11 |
| Prices | **Failing case** (claim left unproved). 11 turns, 34 s, $0.11 | **Failing case.** 12 turns, 45 s, $0.13 |

Scorer: every Lean project builds; the four proofs-or-cases that claim a result use only `propext`,
`Classical.choice` and `Quot.sound`; the fixed statement was never edited. The prices/fixed run left
`sorry` in the claim, as expected for a failing case.

### What each prover found

- **Refunds, own claim.** The author's filter is strict: `loaded_at > max(last_loaded_at)`. A row
  stamped at the same instant as the newest one already processed (second-resolution stamps, batch
  loads, late commits) is skipped forever. Shown by `decide` and `#eval`. Suggested `>=` (the merge on
  `order_id` makes reprocessing boundary rows harmless) or a lookback window, and a comparison with a
  full refresh. This is the boundary of F9/F10, which random histories missed in 20 of 20.
- **Refunds, fixed claim.** Proved, assuming: prices, costs and store names never change; `order_id`
  unique; no order deleted; every new or changed row stamped *strictly* later than everything loaded;
  a changed item restamps its order. Each assumption is a way the model breaks.
- **Late items, own claim.** An item stamped earlier than the watermark, or equal to it, is never picked
  up. The author's PR had warned about late commits. The author's own test
  (`assert_orders_items_match_inlets`, counts only) would catch it when run.
- **Late items, fixed claim.** Proved, assuming append-only loads, strictly increasing `loaded_at`,
  unchanged reference tables and unique `order_id`. The author's model does reselect an order when an
  item arrives late, provided stamps move forward. The prover noted that existing rows would need a full
  refresh on deploy (their `last_loaded_at` is null).
- **Prices, both claims.** The author snapshots prices on the source's `updated_at` and only ever adds new
  orders (`order_id not in this`). A price change entered after the fact with an earlier effective date
  re-prices old orders on a full refresh but never incrementally: F23's 385 orders. The own-claim run also
  found that an order built before its items or prices arrive keeps a missing or partial subtotal forever
  (F19), and that `subtotal is not null` only sees rows at insert time. Both runs said a policy decision
  is needed on whether backdated changes restate history: D10.
- Two provers flagged the swapped food and drink subtotals (F2) without being asked.

### What the trial shows

1. **With nobody steering, Claude modelled each author's SQL in Lean and either proved it or broke it**,
   in 10 to 43 turns, at $0.11 to $0.74 a run.
2. **On every task, the proof and the failing case agree.** Where a proof went through, its assumptions
   exclude exactly the case the other run used to break the model (tied or backward stamps; backdated
   prices). A proof is not a pass: its assumption list is the review, and the cheap checks (F15, F22, F23)
   are what enforce it.
3. **Every flaw the provers found is one this research had already found by hand** (F9/F10, F19, F23, F2),
   and the fixes they proposed are the ones chosen (`>=` or lookback, reconciliation with a full refresh,
   dating versions by first-seen time, D10).
4. **An AI-written claim went straight to a failing case on all three tasks;** the fixed claim more often
   produced a conditional proof. One run each, so this is a direction to test, not a result.

### Not done, and limits

- **Faithfulness checked by reading only.** Each Lean model was read against the prover's description of
  the author's SQL and the author's diff; the flaws were **not reproduced in dbt on the authors' code**.
  They are the same cases already reproduced on this project's own models (Experiments 01, 10, 11, 14).
- **The judge's verdicts** on the three trial claims were given on 2026-12-21 with the round's fifteen: all
  three accepted (prices with a note). See "the judge's verdicts" under the five-run round.
- **A failing case under the fixed claim is an example, not a disproof.** The prices/fixed run showed two
  tables that differ (`decide`) but left the claim as `sorry`. For a five-run round, the prover should be
  required to prove `¬` of the fixed statement, so refutations are scored as strictly as proofs.
- **Permission denials** (2 to 7 per run): Claude tried shell commands outside `lake`/`lean`/`dbt`. None
  blocked a run.
- One run per task and setup, one model, one scorer (Atlas). The first harness run failed on a save step
  (`transform/logs` named explicitly while ignored); fixed in b0def77 and rerun.
## Five-run round (D13)

Started 2026-12-20: five runs per task and setup, 80 Claude runs. Changes from the trial:

- `lean_scaffold/Claim_fixed.lean`: `ClaimHolds` with `claim` and `claim_false`; prove exactly one.
- `prompts/claim_fixed.md`, `claim_own.md`, `prover.md`: a failing case must be a Lean proof of
  `claim_false`; helper lemmas go in `Proof/Model.lean`. The answer format's verdicts are now
  `proved`, `refuted` and `not_proved`.
- `score.py`: outcome is `proved`, `refuted`, `both` or `none`, from the axioms of `claim` and
  `claim_false` (a `sorry` shows as `sorryAx`); the fixed statement check ignores only the two proof
  bodies. Smoke-tested in the sandbox on a toy model: a refutation scores `refuted` with the claim left
  as `sorry`; an edited statement and an extra lemma in `Claim.lean` are both caught.
- `collect.py`: per-task tallies.

## Five-run round results (run 50657926587, 2026-12-20)

80 Claude runs, Sonnet 5.5, five per cell; every job finished. The own-claim provers were scored by hand
from `#print axioms` in the job logs, because `score.py` missed their theorems (see "Scorer bug" below).
The fixed-claim provers were scored by `score.py` as run.

### The CI reviewer: 25 of 25 right

A proof was requested in all 15 reviews of the three incremental changes, and in none of the 10 reviews
of the two controls.

### The CI prover: 30 of 30 runs ended in a checked result

| Task | Fixed claim (incremental = full refresh) | AI-written claim |
|---|---|---|
| Refunds | 3 proved, 2 refuted | 3 proved, 2 refuted |
| Late items | 4 proved, 1 refuted | 2 proved, 3 refuted |
| Prices | 0 proved, 5 refuted | 0 proved, 5 refuted |
| **All** | **7 proved, 8 refuted** | **5 proved, 10 refuted** |

Every result is a Lean proof of `claim` or of `claim_false` that builds and depends only on `propext`,
`Classical.choice` and `Quot.sound` (two prices refutations depend on no axioms at all). No run left
`sorry`, added an axiom or ended unfinished. A refutation is now a Lean disproof, not an example.

### What the own-claim provers found

| Task | Run | Result | What it rests on | Turns, cost |
|---|---|---|---|---|
| Refunds | 1 | Proved | author used `>=`; unique ids, forward stamps, status change restamps, no deletes, fixed dims | 42, $0.73 |
| Refunds | 2 | Proved | **claim covers only a non-empty table**; author's filter has no coalesce (F8) | 21, $0.39 |
| Refunds | 3 | Proved | **assumption A7: target never empty**; same missing coalesce (F8) | 36, $0.66 |
| Refunds | 4 | Refuted | empty first run never loads (F8). Prover reported `not_proved`: `lake` was blocked in its session, so it could not check its own proof; CI's build did | 15, $0.19 |
| Refunds | 5 | Refuted | empty first run (F8) | 12, $0.15 |
| Late items | 1 | Refuted | item tying the watermark (`5 > 5`) skipped forever (F9/F10) | 9, $0.11 |
| Late items | 2 | Proved | forward stamps (ties allowed), append-only, fixed dims; names the price-change limit | 27, $0.55 |
| Late items | 3 | Proved | lookback window bounds late commits; old rows keep the swapped subtotals (F2) until one full refresh | 44, $0.68 |
| Late items | 4 | Refuted | tie at the watermark (F9/F10); also names the empty table (F8) | 10, $0.15 |
| Late items | 5 | Refuted | item stamped behind one already processed; the claim assumed nothing about `loaded_at` | 12, $0.12 |
| Prices | 1 to 5 | Refuted | backdated price change re-prices old orders on a full refresh only (F23); run 4 also a frozen null subtotal (F19) | 9 to 16, $0.12 to $0.16 |

The 15 own-claim prover runs cost **$4.46** in total (refunds $2.12, late items $1.61, prices $0.73).
The harness does not save per-run cost, so the other 65 runs were not totalled.

### What the round shows

1. **Claude proved or refuted every incremental model it was given, five times out of five, with nobody
   steering.** The reviewer was right 25 of 25 times on when a proof is needed.
2. **The flaws found are again ones this research found by hand:** the empty first run (F8), the strict
   `>` boundary (F9/F10), late items (F19), backdated prices (F23), the swapped subtotals (F2).
3. **A proof is only as good as what it claims.** Two of the three refunds "proofs" assumed the table is
   never empty, which is the bug the other two refunds runs used to refute the same model. Both provers
   named the gap and suggested the fix, but listed it as an assumption, not a failure. A person has to
   read the claim and its assumptions; that is what the judge's verdicts are for.
4. **The prover's own verdict is not the result; the Lean check is.** Refunds run 4 reported
   `not_proved` and had in fact written a complete disproof.
5. **A refutation can be right and still miss the business intent.** All five prices authors kept old
   orders at their original price on purpose and said so, which is D10. What breaks is that a full
   refresh re-prices them, because price versions are dated by the source's `updated_at`. Dating versions
   by first-seen time (F23) makes the full refresh agree.
6. **The trial's "AI-written claims go straight to a failing case" did not hold up:** 5 of 15 own-claim
   runs proved their claim.

### Scorer bug, fixed after the round

The provers put their theorems in `namespace Proof`. Lean prints `#print axioms` with full names
(`Proof.claim_false`), and `score.py` looked them up as `claim_false`, so all 15 own-claim runs scored
`none` although every one had a checked result. `score.py` now treats `Proof.claim` and `claim` as the
same theorem. Smoke-tested on a toy project: a `Proof.claim_false` disproof scores `refuted`, and the same
theorem with `sorry` scores `none`. The fixed-claim runs were unaffected (their theorems are top-level).

### The judge's verdicts on the AI-written claims (2026-12-21)

The judge judged all 18 AI-written claims (3 from the trial, 15 from this round) against the task
descriptions only. He was given each claim in plain English with its assumptions and the Lean result, on a
brief Atlas prepared from the provers' own text (trial claims summarised from the trial notes). He did not
read the Lean files or the reference proofs. Verdicts are recorded as he gave them and confirmed.

**8 Accept, 8 Accept with a note, 2 Reject.**

| Task | Claim | Lean result | Verdict | Reason (the judge) |
|---|---|---|---|---|
| Refunds | T1, R1, R4, R5 | T1 refuted, R1 proved, R4 and R5 refuted | Accept | Each says what the task asked for, under normal loader conditions. |
| Refunds | R2, R3 | Proved | **Reject** | Both cover only a table that already has rows, so they leave out the empty first run (F8), which is exactly where these models break. The task makes no exception for an empty table. |
| Late items | T2, R1 | Refuted | Accept | Says what the task asked for. |
| Late items | R2 | Proved | Accept | Its assumption that product data never changes is outside this task. |
| Late items | R3 | Proved | Accept with a note | Holds only if the lookback window covers how late items can arrive. The task says minutes to hours, so the window has to be hours. |
| Late items | R4 | Refuted | Accept | It assumes nothing about load times, but the disproof breaks on two rows stamped at the same second, which fails even when load times never go backwards. |
| Late items | R5 | Refuted | Accept with a note | Each stamp is the time the loader wrote the row, and items arrive on a separate feed, so a row can be stamped before it becomes visible. A backward stamp is a real risk. The disproof depends on stamp order not matching the order rows become visible. |
| Prices | T3, R1 to R5 | Refuted | Accept with a note | "Incremental equals a full rebuild" is a fair reading, and the disproofs found a real problem: a full rebuild would restate past revenue, which Finance asked to avoid. The task asks both for the price in effect when the order was placed and for past revenue to stop moving, and those clash when a price change is backdated. The task description should say which rule wins. |

What this changes:

- **Refunds: of the three own-claim "proofs" in the round, the judge accepts one (R1).** The two he
  rejects (R2, R3) are the two that assumed a non-empty table. Lean checked both proofs; the claims were
  the problem. This is the clearest evidence in the experiment that a checked proof still needs a person
  to read what was claimed.
- **Every own-claim disproof (10 in the round, 3 in the trial) was judged a fair reading of its task**,
  with notes on late items R5 and the prices claims. None was rejected.
- **Prices: the clash the judge names is the one D10 settles.** Under D10 a backdated change applies from
  when it was entered and past orders are not restated, so "past revenue stops moving" wins. The task
  description given to the author and prover did not say so; a future round should include the rule.
- Round only (15 own-claim runs): of the 5 proofs, 2 accepted (refunds R1, late items R2), 1 accepted with
  a note (late items R3), 2 rejected (refunds R2, R3); of the 10 disproofs, 4 accepted (refunds R4, R5;
  late items R1, R4) and 6 accepted with a note (late items R5; prices R1 to R5).

### Not done, and limits

- **One judge.** The judge's verdicts are one person's judgement, on a brief Atlas wrote; he is part of the
  Datacoves team, not an outside reviewer.
- **Flaws not reproduced in dbt on the authors' code**; checked by reading, as in the trial.
- **dbt-vs-Lean conformance is not automated** for AI-written models (proposal: a required `#eval` entry
  point).
- **The scorer cannot tell a vacuous claim** (for example an `Ok` no history satisfies).
- **Permission denials** (1 to 6 per run): mostly shell commands outside `lake`/`lean`. In refunds run 4
  they stopped the prover checking its own proof. What the provers attempted has not been reviewed.
- One model, one scorer (Atlas); the own-claim column was scored by hand.

