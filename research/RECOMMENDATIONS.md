# Recommendations (Phase 9)

_Written after F1–F20 in `FINDINGS.md`, with later findings noted where they change the advice. Decision D9 (the project lead, 2026-12-14): an order shows the price, cost and store name from when it was placed._

## Bottom line

Proofs are worth it for **stateful models**: incremental models, merges and snapshots. These are models whose table can drift from what a full rebuild would produce. Every incremental bug we found (F1, F5, F7, F8, F13, F19) is the same bug: a layer that no longer matches the layer below it. Tests check the cases someone thought to write, on the data that happens to be there. A proof states the property once, for every input, and names the assumptions it depends on. Those assumptions then become cheap runtime checks.

We applied this to Great Bay's `orders` end to end (F20). The corrected model is proved equal to a full refresh after every run, under five stated assumptions. On the eight defects we found, the original was wrong every time with all 29 tests passing; the corrected model was right every time. When we broke an assumption on purpose, it went wrong exactly as the proof said it would.

Proofs did **not** help with whether the transform itself is right. F2, the swapped food and drink subtotals, sits outside every proof here, and only reading the SQL or a unit test against intended meaning catches it. That is a limit to state plainly, not something to paper over.

## 1. When formal verification is worth the effort

| Worth it | Not worth it |
|---|---|
| Incremental models feeding money or counts that people reconcile | Views and table models that rebuild in full (they match the layer below by construction) |
| Models joined to tables that change after the fact: items, prices, dimensions (F19) | Logic whose risk is meaning (mapping, naming, business rules): use unit tests and review (F2) |
| Watermarks on load time, lookbacks, change detection (F5, F12) | One-off or exploratory models |
| Anything where "a full refresh fixes it" is the current answer | |

A rule of thumb for teams: **if a full refresh would change the numbers, the model needs a stated property, and a proof is the cheapest way to state it precisely.**

## 2. When conventional dbt testing is enough

- For models that rebuild in full: `unique`, `not_null`, relationships and accepted values cover the structure, and unit tests cover the meaning.
- For **checking the proofs' assumptions at runtime**, tests are the right tool. The proofs say which tests matter:
  - one row per order → the existing `unique` tests (F14);
  - no deletions → a target-to-source presence check, periodic (F13, D11);
  - load stamps move forward → `stamps_forward` (F12, F15);
  - no order dated after it was loaded → `assert_orders_not_future_dated` (F20);
  - the batch condition → `monthly_totals` and `newest_matches`, about 80 ms each (F15).
- What tests cannot do is replace the property. All 29 Great Bay tests passed in every failure we reproduced.

## 3. Which transformations benefit most

1. **Incremental models with a watermark filter.** The general theorem (F9) says exactly when they are right: every new or changed row must pass the filter.
2. **Incremental models that join other tables** (F19). The same theorem applies to the joined row, which shows why an `ordered_at` filter cannot see a late item or a price change.
3. **Load-time filters** (F12): correct exactly when the loader's stamps never go backwards. The proof turns a vendor promise into one check.
4. **Deletes** (F13): no filter can handle hard deletes. Use soft deletes, or detect them: a hash of each source row, compared by count and sum per month on every run, caught every delete tested, including ones that cancel out in monthly totals (F21). Build the hash with `dbt_utils.generate_surrogate_key` (MD5, stable) and a small macro to sum it (Experiment 12 README).

## 4. Can the proofs be reused across patterns?

Yes, and this is the strongest practical result. `run_correct_iffG` is stated for **any keyed delete+insert model**, not for Great Bay's `orders`. Great Bay's original proof turned out to be one instance of it (`runWith_is_generic`). The joins (F19) and the corrected model (F20) were each one session, mostly mapping the model onto the pattern.

What a team builds once:
- a library of pattern theorems: watermark, lookback, load stamp, change detection, joins, as-of joins, deletes;
- a conformance harness that runs dbt and the Lean model side by side on generated histories (F10, F19, F20: 424/424, 192/192 and 180/180 runs agree).

What each model needs:
- the mapping onto the pattern;
- its assumptions, written down and reviewed by a person;
- conformance runs.

The per-model risk lives in the assumptions, not the proof. Phase 4's own assumption 5 ("the transform cannot make them differ") hid F19 until the joins were modelled.

## 5. Adopting Lean without making everyone a Lean expert

- **Analytics engineers never write Lean.** They see three things: the assumptions as plain sentences, the runtime checks those assumptions turn into, and a CI job that fails when a proof breaks.
- **One owner per organization** (or an AI agent, see 6) maintains the pattern library.
- **A person must review each specification** for what it leaves out. An independent reviewer found four of our five assumptions false in real projects (`REVIEW.md`), and F19 shows why review matters: the proofs were right about a model that left out the part that breaks.
- **Cost observed here:** about 1,000 lines of Lean in five proof files, each written in one session, each checked in under 3 s. No Mathlib was needed; Batteries was enough.

## 6. How AI agents could generate and maintain specifications and proofs

What we measured:
- **AI review with the proofs** (F17, F18). Given the theorem catalog, Claude found 67/70 answer-key risks against 47/70 without on Sonnet, and 55/70 against 39/70 on Opus. All cited theorems existed. The proofs raise the floor; the gap narrows as the model gets stronger.
- **AI-written proofs.** Every proof here was written by an AI (Atlas), with dbt conformance as the check that the model matches reality. That shows it can be done. It does not show it is safe without review: the same AI wrote the assumption that hid F19, and wrote examples that could not fail three times.

Measured later (F27): with nobody steering, Claude ended 30 of 30 proof attempts with a checked Lean result, and every flaw it found was one already found by hand. A person judging the 18 claims it wrote rejected 2, both of which assumed the table is never empty.

Recommended division of labour: **people own the assumptions; AI writes and maintains the proofs; Lean checks them; conformance tests tie them to dbt.**

## 7. Fit with dbt development and review workflows

| When | What runs | Cost (Great Bay) |
|---|---|---|
| Every PR touching a stateful model | Lean proofs check, with a deliberately broken copy that must fail; dbt-vs-Lean conformance; AI review with the theorem catalog and a menu of checks | Proofs ~1–3 s; AI review ~$0.08 (Sonnet) to ~$0.23 (Opus) per review |
| Every run | Cheap checks from the proofs' assumptions (`monthly_totals`, `newest_matches`, `stamps_forward`, `unique`, the future-date test) | ~80 ms each |
| Periodic, once per period at the end of its settle window (D11) | Row-level target-to-source reconciliation, which also repairs, and catches backdated dimension changes | ~1.2 s here |

## 8. How it complements Datacoves CI/CD

Datacoves already runs dbt builds and tests in CI. The additions are small and fit the same pipeline:
- a Lean job (toolchain plus `lake build`), like `research-ci.yml`;
- a conformance job that runs the existing dbt project on generated histories;
- the AI reviewer as a PR step (`research-8b.yml` shows the shape);
- the cheap checks as ordinary dbt tests.

None of it needs changes to dbt or to the warehouse.

## 9. The corrected `orders` (done: F20, Experiment 11)

The corrected model is in `experiments/11_corrected/corrected/`; the repo's `orders.sql` is unchanged.

1. **Prices, costs and names as of the order date (D9).** `products`, `supplies` and `stores` are dbt snapshots, joined as of `ordered_at`. A full refresh now reproduces the same history, so an incremental run never restates old orders. _This changes what a full refresh means: the corrected full refresh has $718,207 of subtotal against $723,691 for the original, which restates every past order at today's price. Expect historical numbers to move once on adoption._
2. **Late items, late orders and corrections.** Orders and items carry `loaded_at`; a run reprocesses every order whose own or items' stamp is at or after the table's newest stamp. Correct only while stamps move forward (F12), so keep `stamps_forward` for both.
3. **Empty first run.** An empty table selects every order (F8).
4. **Future-dated orders.** A new test fails if an order is placed after it was loaded.

**Proved:** `corrected_always`, the table equals a full refresh after every run, under five assumptions. **Tested:** 8 of 8 defect scenarios fixed with 33 of 33 checks passing; dbt and Lean agree on 180 of 180 runs.

**Still to do in Great Bay itself** (not in scope for Phase 9):
- **Deletes.** Soft deletes upstream, or a row-hash check on every run (F21) with the periodic target-to-source check for repair (F13).
- **F2.** Swap the two `case` branches, and add a unit test on a known order.
- **Backdated dimension changes.** The Experiment 11 model does not catch them per run (F20); dating snapshots by first-seen time designs them out (F23).
- Promoting the corrected model into the repo's `orders.sql`, with the snapshots and the loader's `loaded_at`.

## Today vs later

**Available today**
- The pattern theorems and conformance harness in this branch.
- A corrected, proved incremental model with as-of joins.
- Cheap checks derived from the assumptions.
- AI review with the theorem catalog in CI.

**Longer-term research**
- AI-written proofs tied to dbt by automated conformance runs, which F27 did not have.
- Specifications of meaning, the F2 class of bug, from stated business requirements.
- A future in which teams write the correctness requirement and AI agents produce both the model and its proof obligations. Our results support the proof half, under human review of the assumptions. They say nothing yet about AI-written implementations.

## Limits of this evidence

- One project, with synthetic-looking data.
- One scorer (Atlas) for the AI reviews, and an answer key derived from the proofs.
- The five assumptions were reviewed independently (`REVIEW.md`); the Lean files, and the later items specification (F25), were not.
- Floating point is not modelled; supplies are not in the Lean model.
- The Lean–dbt link is tested, not proved. For the corrected model, only 2 stale runs were compared, both in one hand-written history.
