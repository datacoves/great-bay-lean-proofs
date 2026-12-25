# Independent review of the proof assumptions

The proof that the corrected `orders` model equals a full refresh (`corrected_always`, F20) holds under five assumptions (`research/lean/README.md`, "The assumptions"). This file records the independent review of those assumptions and what changes because of it.

## Reviewer

- The reviewer is a data practitioner who took no part in the research, the Lean specification or the experiments.
- **Date:** 2026-12-16.
- **Question asked:** Great Bay is fictional, so the question was not "is this true of Great Bay's data" but "in real projects like this, do these assumptions hold, and what breaks them?"
- **What the reviewer saw:** a plain-language summary of the research, a simplified side-by-side example (dbt model, Lean model, late-order counterexample, theorem sketch), and the five assumptions in plain English. The reviewer did not review the Lean files.

## The reviewer's answers

| # | Assumption under review | The reviewer's answer |
|---|---|---|
| 1 | The loader stamps rows in order; a corrected record gets a new load time | Design for late-arriving facts regardless. Keep `created_at`, `updated_at` and `loaded_at` / `synced_at` distinct. |
| 2 | Order items are only added, never changed or removed | Item-level changes happen: refunds and returns while the order itself stays valid. |
| 3 | Orders are never hard-deleted | Hard deletes are common. |
| 4 | Price and name changes are not backdated | Backdated changes happen all the time. |
| 5 | Duplicates are not loaded | Assume duplicates will be loaded, especially in append-only systems. |

Follow-up questions on assumption 4:

| Question | The reviewer's answer |
|---|---|
| When a change is backdated, does the source record an effective date separately from the entry date? | Sometimes; it depends on the system. |
| In a system with no effective date, what does the business expect to happen to orders already placed? | Either a manual adjustment is booked, or the change applies from "now" forward. |

Follow-up questions on assumption 3 and on reconciliation (2026-12-16 and 2026-12-17):

| Question | The reviewer's answer |
|---|---|
| How do deletes usually reach the warehouse when raw is append-only? | Delete markers from the loader are common: a `deleted = true` flag or a `deleted_at` timestamp on a new row. A full extract of the source may be needed for reconciliation, but it is too expensive to be the default way deletes are caught. |
| How long after a period ends can changes to it still arrive (the settle window)? | It depends on the business. Rules of thumb: refunds, returns and corrections land within about 60 days, depending on the return policy; one-off adjustments within the quarter; deletes rarely after 30 days. After a period is reprocessed, its values should not change except for rare one-offs, especially revenue and margins, where history must not drift. |

The reviewer also asked how the Lean work is validated: the proofs are checked by Lean against every load history that meets the assumptions, with no data; the Lean model is matched to the dbt SQL by conformance runs on synthetic histories (sampling, like tests); and the assumptions are watched on real loads by dbt checks. The gap between the SQL and its Lean model is covered by testing and review, not by proof.

## Verdict

Four of the five assumptions are false in real projects (2, 3, 4, 5), and the first is true only if it is checked. The proof stands as a statement about the model, but the model must not rely on these assumptions in practice. Each one is either **designed out** (the model changes and a new proof shows it no longer needs the assumption) or **detected** (a dbt check on every load or on a schedule, with a Lean scenario in CI showing what the check protects against).

## What changes

| # | Treatment | Change | Status |
|---|---|---|---|
| 1 | Design out, plus one check | The specification states what each time column means: `ordered_at` (business time), `updated_at` (when the source edited the row), `loaded_at` (when the loader wrote it). Selection relies only on `loaded_at` never moving backwards, enforced by a check on every load. | Done for orders and dimensions (F22, F23) |
| 2 | Design out | Each order item keeps its latest version and a status (active, refunded, returned, removed); an order with any changed item is re-selected. New Lean model of items and a new proof. | Done (F25) |
| 3 | Design out, plus a periodic settle check | Raw stays append-only. A loader delete marker (`deleted = true` or `deleted_at`) arrives as a new row, the L1 dedup keeps it as the order's latest row, and `orders` drops any order whose latest row is marked deleted. Each period is re-extracted once when its settle window ends (D11), which catches a delete the loader never marked. The row hash (F21) stays as the per-run alarm. | Decided (D11). The settle-point check is done (F24); dropping orders on a delete marker is not built |
| 4 | Design out, by definition (D10) | An order keeps the values **known when it was placed**. Snapshot versions are dated by when they were first seen, not by the source's `updated_at`, so a backdated change takes effect from when it was entered. Corrections to past orders are booked as separate adjustment records, never by restating orders. What remains to check: no order is dated in the future (existing test) and the snapshot history is never rebuilt. | Done (F23, F24) |
| 5 | Design out, plus the existing alarm | Deduplicate at L1, keeping the latest load per key, and prove that everything downstream then holds. The existing `unique` test stays as the alarm. | Done for orders (F22); item duplicates are not deduplicated |

**Net effect:** the five assumptions shrink to roughly one, that `loaded_at` never moves backwards, checked on every load, plus two operating rules (snapshot history is never rebuilt; a closed period is never rewritten) and one stated window (D11), each with its own check.

## Still open

- ~~How deletes arrive once raw is append-only (F22).~~ Settled by the reviewer's answer: loader delete markers, plus the settle-window re-extraction (D11).
- The settle window is a business setting. One quarter is the default from the reviewer's rules of thumb; a source with a longer return or adjustment window needs a longer one.

- Independent review of the new items specification (assumption 2). The reviewer's answers define what it must handle; they do not review it.
- Untested gaps listed before this review: what old orders match in the first snapshot, two changes between snapshot runs (the middle value is never recorded, so orders placed while it applied get the earlier one), and snapshots having to run before `orders`. D10 does not close these.
