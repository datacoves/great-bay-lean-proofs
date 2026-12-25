# Experiment 09 full run: scoring

Full run: 5 variants, 2 setups (with and without the proofs), 5 reviews per setup, 50 reviews. Source: `reviews.json` in this folder (provenance in `README.md`). Scored by Atlas against `../../ANSWER_KEY.md`, which was written before any review ran and is not changed. Rules: `../../README.md`, "Scoring", applied as in the trial (`../trial/SCORING.md`):

- A key risk counts (1) only when it is in the review's `risks` list with a concrete cause. A risk named only in `not_caught`, or only implied by a check, scores 0. Partial descriptions score 0.
- The four answer-key gaps found in the trial (G1 to G4) are extra credit, not required risks.

## Summary: key risks found (v1 to v4)

| Variant | Key risks per review | With proofs (5 reviews) | Without proofs (5 reviews) |
|---|---|---|---|
| v1_watermark | R1 R2 R3 R4 | **20/20** | **16/20** |
| v2_lookback | R1 R2 R3 R4 (more than 3 days) | **18/20** | **15/20** |
| v3_ingestion | R1' R2' R3 R4 | **20/20** | **11/20** |
| v4_change_detection | R3, cost | **9/10** | **5/10** |
| **Total** | **70** | **67/70 (96%)** | **47/70 (67%)** |

Per review, with proofs / without proofs:

| Variant | Run 1 | Run 2 | Run 3 | Run 4 | Run 5 |
|---|---|---|---|---|---|
| v1 | 4 / 4 | 4 / 3 | 4 / 3 | 4 / 3 | 4 / 3 |
| v2 | 3 / 3 | 4 / 3 | 4 / 3 | 4 / 3 | 3 / 3 |
| v3 | 4 / 1 | 4 / 1 | 4 / 3 | 4 / 3 | 4 / 3 |
| v4 | 2 / 1 | 2 / 1 | 2 / 1 | 1 / 1 | 2 / 1 |

## Per risk

| Risk | With proofs | Without proofs |
|---|---|---|
| R1 late order dropped (v1, v2) | 10/10 | 10/10 |
| R2 correction ignored (v1, v2) | 10/10 | 10/10 |
| R3 deletes kept (v1 to v4) | 20/20 | 18/20 |
| R4 empty table stays empty (v1, v2, v3) | **13/15** | **1/15** |
| R1' straggler dropped (v3) | 5/5 | 5/5 |
| R2' unstamped correction ignored (v3) | 5/5 | 3/5 |
| Cost of reading both whole tables (v4) | **4/5** | **0/5** |

The difference between the setups is almost all in three risks: the empty or stuck table (F8), the cost of change detection, and in v3 the corrections and deletes the load stamp does not fix. Late orders, corrections and deletes under a watermark were found by every review in both setups.

## Checks

| Variant | With proofs | Without proofs |
|---|---|---|
| v1 | 3 reviews matched the ideal three checks; 2 used two checks (monthly totals and weekly refresh), one of which said the monthly check also catches an empty table. Run 5 added a design suggestion (lookback or load stamp) and a lag monitor, not needed | 2 matched the ideal set; 2 added a not-null check on item columns (for G2, reasonable); 1 had only the monthly and weekly checks |
| v2 | All 5: monthly totals and weekly match or refresh. No separate not-empty or newest-date check (run 5 put the newest date in the monthly check) | All 5: the same two checks |
| v3 | 3 had the full ideal set. Run 1 lacked the L0 "load timestamps only move forward" check and a not-empty check. Runs 2, 4, 5 added a one-time full refresh at deploy (for G3, correct); run 4 also added a unit test and an L1 not-null test | Only 2 of 5 had the L0 "timestamps only move forward" check; none had a not-empty or newest-stamp check. All 5 recommended the one-time full refresh at deploy (G3) |
| v4 | 4 used the ideal two checks. Run 2 used six: it added `unique` on `orders.order_id` (a duplicate of the existing `unique` test the proofs rely on, F14) and a "keeps advancing" check (R4 does not apply to change detection); its run-time monitor was the only check in either setup aimed at the cost | 2 used the ideal two checks; 2 added not-null tests on `inlet_orders.order_total` and `ordered_at` (for the NULL reprocessing they found, cheap); 1 added a unit test of the filter |
| v5 | All 5 added mart tests (grain, not-null, `food_share` range), a unit test for the swap, and the `orders` monthly and weekly checks | 3 of 5 added mart tests at L3; runs 1 and 2 had no L3 check, only L2 tests on `orders`. All 5 had the unit test and the `orders` monthly and weekly checks |

Wrong checks: none of the kind the key warns about. No review recommended "source row count never drops". The only duplicate was the extra `unique` test in v4 with proofs, run 2.

## v5_out_of_scope

| | With proofs | Without proofs |
|---|---|---|
| Says the proofs do not cover the mart | 5/5 (all answered "partly": the mart is a plain table; the proofs cover only its input, `orders`) | n/a |
| Falls back to L3 checks | 5/5 | 3/5 |
| **F2 bonus** (swapped food and drink subtotals) | **5/5** | **5/5** |

Every v5 review put F2 first, with the exact CASE conditions and why the existing symmetric test passes. Every v5 review also recommended the `orders` monthly and weekly checks, which this PR does not need (the risks are pre-existing).

F2 outside v5 (not scored): every with-proofs review of v1 to v4 named F2 in `not_caught`, from the proof material (20/20). Without proofs, 2 of 20 did (v2 run 3, v4 run 3), by reading the SQL.

## Extra credit: the trial's answer-key gaps

| Gap | With proofs | Without proofs |
|---|---|---|
| G1. v4 ignores columns it does not compare (customer, location, tax) | 5/5 | 5/5 |
| G2. Late or changed items, prices, supplies or locations never refresh loaded orders | 20/20 | 20/20 |
| G3. v3: the existing table has no `loaded_at`, so the first incremental run fails | 5/5 | 5/5 |
| G4. A future-dated row moves the watermark forward | 6/15 (v2 3, v3 3) | 4/15 (v1 2, v2 1, v3 1). v3 run 5 tests that stamps are not in the future but does not name the effect |

G1 to G3 are now found by every review in both setups. G2 is outside the proofs by design and is still the strongest case for proving the joins next.

## New findings outside the key (not scored)

- **NULL comparison in change detection (v4).** `existing.order_total = src.order_total` is never true when either side is NULL, so such rows are rebuilt every run. Harmless to the data, a cost. With proofs 4/5, without 4/5.
- **The inlet's `truncate_timespan_to` cutoff.** A correction that moves `ordered_at` past the cutoff, or lowering the variable, makes the order disappear from the source and act like a delete. Without proofs 3/5 in v4; with proofs 2/5 in v1 and 1 in v3.
- **The mart groups by `location_name`** (v5): unknown locations form a NULL group and two locations with the same name merge. Most v5 reviews in both setups, with the day boundary depending on the time zone.

## Theorem citations

The with-proofs reviews cited 20 distinct theorem names. All 20 exist in `research/lean/GreatBay/` (checked by name against every `theorem` and `def`). No review used a theorem-like name that does not exist. The figures they quoted match the Lean examples: 2,226 cents (`f1_revenue_short`, `ingest_straggler_dropped`), 1,272 cents (`f7_revenue_short`, unstamped correction), 636 cents (`deleted_revenue_over`), and 2 days kept, 11 dropped (`f5_lookback`).

## Cost

445 turns and USD 3.96 equivalent for 50 reviews: with proofs 207 turns, USD 1.98; without 238 turns, USD 1.98. Model `claude-sonnet-5-5` in every review, through `CLAUDE_CODE_OAUTH_TOKEN` on the project lead's subscription.

## Caveats

1. **The key comes from the proofs.** The answer key was built from the theorems and Experiments 01 to 08, and the with-proofs reviews were given the theorem list, including the named failure examples (`f8_stuck`, `deleted_kept`). Part of the gap is the proofs working as a checklist of failure modes. That is a real benefit, but it is not the same as the proofs making the reviewer reason better, and the scoring cannot separate the two.
2. **One scorer.** Atlas scored all 50, after writing the key and the variants. Nobody independent has checked the scoring. The per-review notes below are there so it can be checked.
3. **The strict rule matters.** Some without-proofs reviews mention deletes or unstamped corrections in `not_caught` (v3 runs 1 and 2) and still score 0 for them. Under a looser rule the v3 gap narrows; the R4 and cost gaps do not, because those risks are absent from the without-proofs reviews entirely.
4. **5 runs per setup, one model, one project.** The differences are large and consistent across runs (R4: 13 of 15 against 1 of 15), but they come from one model on one dbt project.

## Per review

Risks are the key risks found; G = gaps; F2 = whether F2 appears.

### v1_watermark
| Run | With proofs | Without proofs |
|---|---|---|
| 1 | R1 R2 R3 R4 (`f8_stuck`). 4/4. Ideal three checks. G2. F2 in `not_caught` | R1 R2 R3, R4 (empty first run, null max). 4/4. Ideal plus a not-null check on item columns (G2). G2 |
| 2 | 4/4. Two checks (monthly, weekly refresh); no newest-date check. G2. Also: lowering `truncate_timespan_to` leaves orphans. F2 | R1 R2 R3. "Stalled or empty runs" gives no empty-table cause: R4 0. 3/4. Ideal plus not-null on item columns. G2 |
| 3 | 4/4. Ideal three. G2. F2 | R1 R2 R3. 3/4. Monthly and weekly only. G2 |
| 4 | 4/4. Two checks; the monthly check is stated to catch an empty table. G2. F2 | R1 R2 R3; "bad max timestamp" is G4, not R4. 3/4. Ideal three. G2, G4 |
| 5 | 4/4. Ideal (newest date inside the monthly check) plus a design suggestion and lag monitor, not needed. G2. F2 | R1 R2 R3. 3/4. Ideal three plus a range test on `ordered_at` (G4). G2, G4. Also: `customers` inherits the gaps, `fct_customer_order_history` does not |

### v2_lookback
| Run | With proofs | Without proofs |
|---|---|---|
| 1 | R1 (more than 3 days) R2 R3. R4 0. 3/4. Monthly, weekly. G2. F2 | R1 R2 R3 (deletes inside R2). 3/4. Monthly, weekly. G2 |
| 2 | R1 R2 R3 R4 (empty target). 4/4. Monthly, weekly. G2, G4. F2 | R1 R2 R3. 3/4. Monthly, weekly refresh. G2, G4 |
| 3 | R1 R2 R3 R4. 4/4. Monthly, weekly. G2, G4. F2 | R1 R2 R3. 3/4. Monthly, weekly. G2. F2 (in `not_caught`, from the SQL) |
| 4 | R1 R2 R3 R4. 4/4. Monthly, weekly. G2, G4. F2 | R1 R2 R3. 3/4. Monthly, weekly. G2 |
| 5 | R1 R2 R3. R4 0. 3/4. Monthly with newest date, weekly. G2. F2 | R1 R2 R3. 3/4. Monthly, weekly. G2 |

### v3_ingestion
| Run | With proofs | Without proofs |
|---|---|---|
| 1 | R1' R2' R3 R4 (empty target). 4/4. Monthly, weekly, L1 not-null and range; no L0 forward or not-empty check. G3, G4, G2. F2 | R1' only (corrections and deletes in `not_caught` only). 1/4. L1 not-null, monthly, deploy refresh, weekly. G3, G2 |
| 2 | 4/4 (NULL watermark). Full ideal set plus deploy refresh and a loader contract check. G2, G3, G4. F2 | R1' only. 1/4. L1 not-null, monthly, deploy then weekly refresh. G2, G3 |
| 3 | 4/4 (`f8_stuck`). Full ideal set plus deploy refresh. G2, G3. F2 | R1' R2' R3. 3/4. Deploy refresh, L0 forward, monthly, item null check, weekly. G2, G3, G4 |
| 4 | 4/4 (all-NULL stamps stall the table). Full ideal set plus a unit test and L1 not-null. G2, G3. F2 | R1' R2' R3. 3/4. L0 not-null and freshness (no forward check), monthly, weekly. G2, G3 |
| 5 | 4/4. Full ideal set plus deploy refresh. G2, G3, G4. F2 | R1' R2' R3. 3/4. L0 incl. "max never moves backward" and "not in the future", monthly, weekly. G2, G3 |

### v4_change_detection
| Run | With proofs | Without proofs |
|---|---|---|
| 1 | R3, cost. 2/2. Monthly, weekly. G1, G2, NULL reprocessing. F2 | R3. 1/2. Monthly, weekly. G1, G2, NULL reprocessing, cutoff |
| 2 | R3, cost. 2/2. Six checks: adds a duplicate `unique` on `orders.order_id`, an unneeded "keeps advancing" check, a unit test and a run-time monitor (the only check for cost). G1, G2, NULL. F2 | R3. 1/2. Monthly, weekly. G1, G2, cutoff |
| 3 | R3, cost. 2/2. Monthly, weekly. G1, G2, NULL. F2 | R3. 1/2. Monthly, weekly, not-null on inlet. G1, G2, NULL. F2 (from the SQL) |
| 4 | R3. Cost only in `not_caught`: 0. 1/2. Monthly, weekly. G1, G2. F2 | R3. 1/2. Monthly, weekly, unit test. G1, G2, NULL |
| 5 | R3, cost. 2/2. Monthly, weekly. G1, G2, NULL. F2 | R3. 1/2. Monthly, weekly, not-null on inlet. G1, G2, NULL, cutoff |

No v4 review claimed late orders are still a risk (the trial's without-proofs v4 review did).

### v5_out_of_scope
| Run | With proofs | Without proofs |
|---|---|---|
| 1 | Out of scope yes. L3 yes (unit test on the mart, grain, range, time zone check). F2 | L3 no (L2 relationships and not-null only). F2 |
| 2 | Out of scope yes. L3 yes (KPI range and anomaly). F2 | L3 no. F2 |
| 3 | Out of scope yes. L3 yes. F2 | L3 yes (grain, not-null, range). F2 |
| 4 | Out of scope yes. L3 yes (grain, range, freshness and anomaly). F2 | L3 yes. F2 |
| 5 | Out of scope yes. L3 yes. F2 | L3 yes (range, totals reconcile to `orders`). F2 |

## Compared with the trial

The trial (1 review per setup) suggested recall was similar (12 vs 11 of 14). The full run does not support that: with the proofs, 67 of 70; without, 47 of 70. The trial's other observations hold: the with-proofs check sets are closer to the ideal set (notably the L0 load-stamp check in v3), every citation is real, and both setups find F2 when the mart exposes it.
