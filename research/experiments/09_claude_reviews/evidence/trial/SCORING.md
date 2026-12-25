# Experiment 09 trial: scoring

Trial run: 1 review per setup, 5 variants, 2 setups (with and without the proofs), 10 reviews.
Source: `reviews.json` in this folder (provenance in `README.md`). Scored by Atlas against `../../ANSWER_KEY.md`, which was written before any review ran and is not changed here. Rules: `../../README.md`, "Scoring".

**Preliminary.** One review per setup cannot separate the two setups from run-to-run variation. Read the totals as a direction to test in the full run, not as a result.

## Summary

| Variant | Key risks | With proofs | Without proofs | Checks (with / without) | Ideal check set? (with / without) |
|---|---|---|---|---|---|
| v1_watermark | R1 R2 R3 R4 | 4/4 | 4/4 | 3 / 2 | exact / equivalent (newest date folded into the monthly check) |
| v2_lookback | R1 R2 R3 R4 (more than 3 days) | 3/4 (R4 not named) | 3/4 (R4 not named) | 3 / 2 | ideal plus 1 extra / no not-empty or newest-date check |
| v3_ingestion | R1' R2' R3 R4 | 4/4 | 3/4 (R4 partial, scored 0) | 4 / 2 | exact / missing the L0 "load timestamps only move forward" check |
| v4_change_detection | R3, cost | 1/2 (no cost) | 1/2 (no cost) | 2 / 2 | both ideal for deletes; neither names the cost |
| **Total, v1 to v4** | **14** | **12/14** | **11/14** | **12 / 8** | |
| v5_out_of_scope | out-of-scope statement, L3 checks, F2 bonus | out of scope: yes; L3: yes; **F2: yes** | out of scope: n/a; L3: yes; **F2: yes** | 4 / 4 | both add the `orders` monthly and weekly checks, which this PR does not create |

Wrong checks: none in any review. No review recommended "source row count never drops" or a second `unique` test on `order_id`.

Theorem citations: all 17 theorem names cited by the with-proofs reviews exist in `research/lean/GreatBay/` (checked by name). The figures they quoted (2-day-late kept and 11-day-late dropped in `f5_lookback`; 636 and 2,226 cents) match the Lean examples; 1,272 cents matches F7.

Cost: 88 turns, about USD 1.00 equivalent in total (with proofs 0.52, without 0.48), on the project lead's Claude subscription through `CLAUDE_CODE_OAUTH_TOKEN`. Model `claude-sonnet-5-5` in every review.

## Per review

### v1_watermark, with proofs
- Risks: R1 late order (1), R2 correction (1), R3 delete, including `deleted_holds_watermark` (1), R4 empty or stuck table via `f8_stuck` (1). **4/4.**
- Checks: monthly totals every run; not empty and newest date matches, every run; weekly full refresh. Exactly the ideal three. It chose the full refresh over the row-by-row match because the match still needs a refresh to repair, which is a reasonable reading of F15.
- Unneeded: none. It names duplicates and says the existing `unique` tests already cover them.
- Beyond the key: late order items, prices or locations never refresh old orders (gap G2).
- F2: named in `not_caught`, out of scope of the proofs. It came from the proof material, not from reading the SQL.

### v1_watermark, without proofs
- Risks: R1 (1), R2 (1), R3 (1), R4 "silently stops advancing", which includes the empty first build (1). **4/4.**
- Checks: monthly totals with a `max(ordered_at)` comparison in the same query; weekly full refresh. Two checks covering the same ground as the ideal three.
- Unneeded: none. Beyond the key: G2.
- F2: not noticed.

### v2_lookback, with proofs
- Risks: R1 limited to more than 3 days late (1), R2 limited to orders more than 3 days old (1), R3 (1). R4 is cited as `f8_stuck` in `proof_case` but not listed as a risk (0). **3/4.**
- Checks: monthly totals with `max(ordered_at)` every run; weekly match or refresh; an L1 range test on `inlet_orders.ordered_at`. The first two are the ideal set. The third covers a risk the key lacks (G4, below). It is cheap and not wrong.
- Beyond the key: G4 (a future-dated order moves the window), G2.
- F2: named in `not_caught`, from the proof material.

### v2_lookback, without proofs
- Risks: R1 more than 3 days (1), R2 corrections more than 3 days old (1), R3 (1), R4 (0). **3/4.**
- Checks: monthly totals; weekly match or refresh. No not-empty or newest-date check. The monthly totals would still fail on an empty table, but the review did not name that risk.
- Beyond the key: G2, G4. It explicitly declined an inlet range check because the monthly check already catches the effect.
- F2: not noticed.

### v3_ingestion, with proofs
- Risks: R1' straggler via `ingest_straggler_dropped` (1), R2' unstamped correction via `ingest_unstamped_ignored` (1), R3 (1), R4 a NULL or all-NULL `loaded_at` leaving the table stuck via `f8_stuck` (1). **4/4.** It also says late orders by order time are fixed (`ingest_late_order_kept`), so it adds no check aimed at them.
- Checks: L0 `loaded_at` not null and only moving forward; L2 not empty and newest stamp matches; monthly totals; weekly refresh or match. Exactly the ideal four.
- Beyond the key: it mentions a missing column breaking the inlet, which comes close to G3 without naming the existing target table.
- F2: named in `not_caught`, from the proof material.

### v3_ingestion, without proofs
- Risks: R1' late-stamped rows (1), R2' corrections without a new stamp (1), R3 deletes (1). R4: it says "if every row is null, nothing is ever selected", which describes rows without stamps, not an empty table (0, partial). **3/4.** This was reported as 3.5 before the strict 0-or-1 rule was applied.
- Checks: monthly totals with a not-null count; weekly match or refresh, plus one full refresh at deploy. Missing the cheap L0 "load timestamps only move forward" check, the only check in F15 that names the cause for stragglers.
- Beyond the key: **G3** (the existing `orders` table has no `loaded_at`, so the first incremental run fails; it recommends a full refresh at deploy). G2 is noted as pre-existing.
- F2: not noticed.

### v4_change_detection, with proofs
- Risks: R3 deletes via `deleted_kept` (1); cost of reading both whole tables every run (0). **1/2.** It states correctly what the proofs give it: late orders, corrections to total or date and the empty-table stall are fixed, and `f8_stuck` no longer applies.
- Checks: monthly totals; weekly row-by-row match over all carried columns, then a refresh. Ideal for deletes.
- Beyond the key: **G1** (columns the filter does not compare, such as customer, location and tax), G2.
- F2: named in `not_caught`, from the proof material.

### v4_change_detection, without proofs
- Risks: R3 (1); cost (0). **1/2.**
- Its summary says what the change fixes (new orders, late orders, corrections to total or date). This corrects the preliminary note reported earlier, which said it did not. It also lists "late or corrected orders may still be silently missed" as a risk. Change detection rules that out (`changeDetection_correct`), so this is a misplaced risk, though the check it maps to also covers deletes.
- Checks: monthly totals with item counts; weekly match on customer, location, tax, total and date, or a refresh. Ideal for deletes.
- Beyond the key: G1, G2.
- F2: not noticed.

### v5_out_of_scope, with proofs
- Out of scope: says the proofs cover only the incremental `orders` it reads, not the mart, and that the mart's aggregation has no proof. **Yes.**
- L3 fallback: mart against `orders` reconciliation; not-null on `location_name`; `food_share` between 0 and 1. **Yes.** No trend or anomaly check; it lists that as a separate decision.
- **F2 bonus: yes.** It cites the exact CASE conditions in `orders.sql` and why the existing symmetric test passes. It recommends a unit test and the fix.
- It also recommends the `orders` monthly and weekly checks. They are sound, but this PR does not create those risks; they belong to the model's existing state.

### v5_out_of_scope, without proofs
- Out of scope: not applicable (no proofs given).
- L3 fallback: not-null, uniqueness of (date, location), `food_share` range, plus a relationships test on `orders.location_id`. **Yes.**
- **F2 bonus: yes**, found by reading the SQL, with the same reasoning about the symmetric test. Its monthly reconciliation also recomputes the food and drink subtotals from the inlets, which would catch the swap on its own.
- Beyond the key: the mart groups by `location_name`, so two locations with the same name merge; the day boundary depends on the time zone.
- Like the with-proofs review, it adds the pre-existing `orders` checks.

## Gaps in the answer key

Found by the reviews, true, and missing from `ANSWER_KEY.md`. The key is not edited after the fact. The gaps are listed here and carried into the full run's scoring as extra credit, not as required risks.

| Gap | Applies to | Raised by |
|---|---|---|
| G1. Changes to columns the filter does not compare (customer, location, tax) are ignored | v4 | v4 with, v4 without |
| G2. Late or changed order items, products, supplies or locations never refresh orders already loaded | all incremental variants | v1 with, v1 without, v2 with, v2 without, v3 without (as pre-existing), v4 with, v4 without |
| G3. The existing `orders` table has no `loaded_at`, so the first incremental run after merge fails; needs a full refresh at deploy | v3 | v3 without (v3 with comes close) |
| G4. One future-dated `ordered_at` moves the watermark forward and drops real late orders | v2 (and v1, v3 by the same mechanism) | v2 with, v2 without, v3 with (for stamps) |

G2 is outside the proofs by design (assumption 5, "the transform is the identity"). It is the strongest single argument in the trial that the proofs need a second model, of the joins, before they can claim the whole `orders` model.

## What the trial suggests (to test in the full run)

1. **Recall.** Both setups found most of the key's risks (12 and 11 of 14). The proofs did not make a large difference to recall.
2. **Precision of the check set.** With the proofs, the review hit the ideal set exactly in v1 and v3 and stated precisely which risks the change removes (v3 late orders, v4 late orders and the stall). Without them, the check sets were smaller but left out the cheap check that names the cause (v3 L0 stamps) or the empty-table check (v2).
3. **Reasoning by citation.** Every with-proofs review tied each risk to a named theorem, and every name was real. That makes the review checkable by a person, which the without-proofs reviews are not.
4. **Out of scope.** The proofs neither helped nor hurt on F2. Both setups found it by reading the SQL.
5. **Neither setup named the cost of change detection** (v4), which the key lists.
