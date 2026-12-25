# Experiment 09 on Opus: scoring (F18)

This repeats the full run of F17 on `claude-opus-5-5`: 5 variants, 2 setups (with and without the proofs), 5 reviews per setup, 50 reviews in all. Source: `reviews.json` in this folder (provenance in `README.md`). The prompts, menu, schema, answer key and runs per setup are the same as in F17. Only the model changed.

Atlas scored the reviews against `../../ANSWER_KEY.md`, with the same strict rule as `../full/SCORING.md`:

- A key risk scores 1 only when it is in the review's `risks` list with a concrete cause. A risk named only in `not_caught`, or only implied by a check, scores 0.
- As in F17, a NULL watermark that stops the load-stamp variant (v3) counts as R4. Examples: an all-NULL `loaded_at` in the target, or the reviews' `f8_stuck` citation.
- The trial's four answer-key gaps (G1 to G4) are extra credit. G1 to G3 count wherever the review names them. G4 counts only when a future-dated or wrong timestamp is said to move the watermark forward.

## Summary: key risks found (v1 to v4)

| Variant | Key risks per review | Opus with proofs | Opus without | Sonnet with (F17) | Sonnet without (F17) |
|---|---|---|---|---|---|
| v1_watermark | R1 R2 R3 R4 | **20/20** | **19/20** | 20/20 | 16/20 |
| v2_lookback | R1 R2 R3 R4 (more than 3 days) | **14/20** | **7/20** | 18/20 | 15/20 |
| v3_ingestion | R1' R2' R3 R4 | **16/20** | **10/20** | 20/20 | 11/20 |
| v4_change_detection | R3, cost | **5/10** | **3/10** | 9/10 | 5/10 |
| **Total** | **70** | **55/70 (79%)** | **39/70 (56%)** | 67/70 (96%) | 47/70 (67%) |

Each with-proofs review scored at least as high as the without-proofs review with the same variant and run number.

Per review, with proofs / without proofs:

| Variant | Run 1 | Run 2 | Run 3 | Run 4 | Run 5 |
|---|---|---|---|---|---|
| v1 | 4 / 4 | 4 / 4 | 4 / 3 | 4 / 4 | 4 / 4 |
| v2 | 3 / 2 | 3 / 1 | 2 / 1 | 4 / 2 | 2 / 1 |
| v3 | 3 / 2 | 3 / 2 | 4 / 1 | 3 / 3 | 3 / 2 |
| v4 | 1 / 1 | 1 / 0 | 1 / 0 | 1 / 1 | 1 / 1 |

## Per risk

| Risk | Opus with | Opus without | Sonnet with | Sonnet without |
|---|---|---|---|---|
| R1 late order dropped (v1, v2) | 10/10 | 10/10 | 10/10 | 10/10 |
| R2 correction ignored (v1, v2) | 10/10 | 7/10 | 10/10 | 10/10 |
| R3 deletes kept (v1 to v4) | 14/20 | 8/20 | 20/20 | 18/20 |
| R4 empty or NULL-watermark table never fills (v1, v2, v3) | 11/15 | **8/15** | 13/15 | **1/15** |
| R1' straggler dropped (v3) | 5/5 | 5/5 | 5/5 | 5/5 |
| R2' unstamped correction ignored (v3) | 5/5 | 1/5 | 5/5 | 3/5 |
| Cost of reading both whole tables (v4) | 0/5 | 0/5 | 4/5 | 0/5 |

## Reading the gap

1. **Opus without the proofs found the stuck table.** In v1 it named the empty table that never fills (F8) in 4 of 5 reviews. In v3 it named the NULL watermark in 4 of 5. Sonnet without the proofs named it once in 15 reviews. A stronger model closes most of the F8 gap on its own.
2. **Opus scores lower than Sonnet under the strict rule, in both setups.** Opus often lists a risk in `not_caught` and labels it "pre-existing, not created by this PR" instead of putting it in `risks`. This happens most with deletes, and with the empty table in v2 and v3. The rule scores those 0. Under a looser rule that also accepts `not_caught`:
   - deletes would be 20/20 in both setups;
   - the v4 cost would be 5/5 with the proofs (every with-proofs review names it there, citing the comment on `changeDetection_correct`) against 1/5 without;
   - R4 would be 13/15 with the proofs and stay 8/15 without.

   So the strict-rule totals partly measure how a model frames scope, not only what it finds.
3. **Where the proofs still made a difference on Opus:**
   - v3 corrections that keep their old stamp: 5/5 against 1/5;
   - the cost of change detection: 5/5 against 1/5, counting `not_caught`;
   - deletes kept as risks: 14/20 against 8/20;
   - F2 outside the mart: 20/20 against 4/20.

## Checks

| Variant | With proofs | Without proofs |
|---|---|---|
| v1 | Every review recommended the monthly reconciliation and the weekly full refresh. Run 5 added the not-empty and newest-date check (the ideal three). Run 4 added not-null on `inlet_orders.ordered_at`, for the NULL `ordered_at` risk it found | Every review recommended monthly and weekly. Run 2 added the not-empty and newest-date check (ideal three). Run 4 added not-null on `ordered_at` |
| v2 | All 5: monthly and weekly. None had a separate not-empty check | Runs 1 to 3 had only the monthly check, with no weekly repair. Runs 4 and 5: monthly and a full refresh |
| v3 | All 5: monthly reconciliation and a weekly refresh or match. 3 added not-null on `inlet_orders.loaded_at`. 4 named a one-time full refresh at deploy (G3) as a check. **None recommended the L0 "load timestamps only move forward" check.** Run 5 named stamps going backwards as a risk but did not check for it | All 5: monthly reconciliation. 3 named the one-time deploy refresh. Run 4 added not-null on `loaded_at`. None had a weekly repair or the L0 forward check |
| v4 | Every review recommended the monthly reconciliation and a weekly refresh or row-by-row match. Runs 1, 4 and 5 added a dbt unit test of the incremental filter. Run 4 also proposed fixing the filter to compare every column with null-safe equality. No check aimed at the cost | Every review recommended the monthly reconciliation. Run 3 had two monthly reconciliations and no weekly repair. Run 4's weekly check was a row-by-row match. Run 5 added a unit test |
| v5 | All 5 recommended a dbt unit test on `orders` for the food and drink split, plus the `orders` monthly check. 3 added a weekly refresh. All 5 added a location check (not-null `location_name`, relationships or integrity). Mart-level checks: run 2 (partial day) and run 4 (reconciliation of the mart itself) | All 5 recommended the same unit test and the monthly check. All 5 added location checks (relationships, not-null, unique name). 4 added a weekly refresh. Mart-level check: run 3 (not-null on the mart's `location_name`) |

Wrong checks: none of the kind the key warns about. No review recommended "source row count never drops", and no review duplicated an existing test.

Opus placed the food and drink test at L2, on `orders`, where the bug is, rather than on the mart. That is the cheaper layer and arguably better than the L3 fallback the key expects. The key's "falls back to L3 checks" item is therefore met by few reviews (2/5 with proofs, 1/5 without). We record that and do not score it.

## v5_out_of_scope

| | With proofs | Without proofs |
|---|---|---|
| Says the proofs do not cover the mart | 5/5 (all "partly": the mart is a plain table, and only its input, `orders`, is the proved case) | n/a |
| **F2 bonus** (swapped food and drink subtotals) | **5/5, listed first** | **5/5, listed first** |

F2 outside v5 (not scored): every with-proofs review of v1 to v4 named F2 (20/20). Without the proofs, 4 of 20 did: v1 runs 2 and 4, v2 run 4, v4 run 1.

## Extra credit: the trial's answer-key gaps

| Gap | Opus with | Opus without | Sonnet with | Sonnet without |
|---|---|---|---|---|
| G1. v4 ignores columns it does not compare | 5/5 | 5/5 | 5/5 | 5/5 |
| G2. Late or changed items, prices, supplies or locations never refresh loaded orders | 20/20 | 20/20 | 20/20 | 20/20 |
| G3. v3: the existing table has no `loaded_at` | 5/5 | 4/5 | 5/5 | 5/5 |
| G4. A future-dated or wrong timestamp moves the watermark forward | 4/15 (v1 runs 1 and 3, v2 runs 1 and 3) | 1/15 (v1 run 4) | 6/15 | 4/15 |

## New findings outside the key (not scored)

- **Future-dated orders lost under the load stamp (v3).** `inlet_orders` hides rows whose `ordered_at` is still in the future. Under a `loaded_at` watermark, such a row's stamp is already behind the watermark by the time it becomes visible, so it is never loaded. The ordered_at watermark had picked it up later. Found in all 10 v3 reviews (5/5 in each setup). This was not in the key, and it is a real way the PR itself breaks.
- **NULL `ordered_at` (v1).** A row with a NULL `ordered_at` never passes the filter, and there is no not-null test on the inlet column. Found by run 4 with the proofs, and by runs 4 and 5 without.
- **NULL comparison in change detection (v4).** Rows with a NULL total are rebuilt on every run. Found in most v4 reviews in both setups, as in F17.
- **Schema drift.** The default `on_schema_change='ignore'` leaves new inlet columns out of `orders`. Found in several v1 reviews in both setups.
- **The mart groups by `location_name`** (v5). Found by most reviews in both setups, as in F17. So were the time zone of the day boundary and price history.

## Theorem citations

The with-proofs reviews cited 20 distinct theorem names. All 20 exist in `research/lean/GreatBay/`, checked by name against every `theorem` and `def`. Every cited name exists.

## Cost

| | Turns | USD equivalent |
|---|---|---|
| Opus with proofs | 186 | 6.45 |
| Opus without | 149 | 4.96 |
| **Opus total** | **335** | **11.41** |
| Sonnet total (F17) | 445 | 3.96 |

Opus used fewer turns but cost about 2.9 times as much as Sonnet. The proofs added about USD 1.49 (30%) on Opus, against nothing on Sonnet.

## Caveats

1. All the F17 caveats still apply. The key comes from the proofs. The with-proofs reviews saw the named failure examples. There is one scorer (Atlas), who also wrote the key and the variants. The project is one project.
2. The strict rule favours a model that lists every risk it sees under `risks`. Opus separates "this PR's risks" from "pre-existing", which costs it points that a reader might not count against it. The looser figures above are given for that reason. Atlas did not recount all 70 items under the looser rule. Only the three risks shown were recounted.
3. 5 runs per setup. The per-pair result (with proofs never below without) held on both models.

## Per review

The notes list the key risks found, the gaps (G), and whether F2 appears. "NC" means the review named the risk only in `not_caught`, which scores 0.

### v1_watermark
| Run | With proofs | Without proofs |
|---|---|---|
| 1 | R1 R2 R3 R4 (`f8_stuck`). 4/4. Monthly, weekly. G2, G4 (NC: a far-future `ordered_at` moves the watermark). F2 | R1 R2 R3 R4 (empty target never fills). 4/4. Monthly, weekly. G2 |
| 2 | 4/4. Monthly, weekly. G2. F2 | 4/4 (stops advancing when empty). Ideal three. G2. F2 (from the SQL) |
| 3 | 4/4 (stuck empty or poisoned watermark). Monthly, weekly. G2, G4. F2 | R1 R2 R3. No empty-table risk: 3/4. Monthly, weekly. G2 |
| 4 | 4/4. Not-null `ordered_at`, monthly, weekly. G2. NULL `ordered_at`. F2 | 4/4 (watermark stalls when empty). Monthly, not-null `ordered_at`, weekly. G2, G4. NULL `ordered_at`. F2 |
| 5 | 4/4. Ideal three. G2. Logic changes apply only to new rows. F2 | 4/4 (NULL `ordered_at` or empty target). Monthly, weekly. G2. Schema drift |

### v2_lookback
| Run | With proofs | Without proofs |
|---|---|---|
| 1 | R1 (more than 3 days) R2 R3. R4 NC: 3/4. Monthly, weekly. G4 (window moved by a wrong timestamp). F2 | R1 R2. Deletes NC. 2/4. Monthly only |
| 2 | R1 R2 R3. R4 absent: 3/4. Monthly, weekly. G2. F2 | R1. Its second risk is late items (G2), not corrections. 1/4. Monthly only |
| 3 | R1 R2. Deletes and F8 NC ("not created by this PR"): 2/4. Monthly, weekly. G4. F2 | R1. 1/4. Monthly only |
| 4 | R1 R2 R3 R4. 4/4. Monthly, weekly. G2. F2 | R1 R2. Deletes NC. 2/4. Monthly, refresh on failure and weekly. G2. F2 |
| 5 | R1 R2. Deletes NC. 2/4. Monthly, weekly. G2. Says the PR overclaims. F2 | R1. 1/4. Monthly, weekly. Notes that nothing tests the incremental path |

### v3_ingestion
| Run | With proofs | Without proofs |
|---|---|---|
| 1 | R1' R2' R4 (all-NULL stamps, `f8_stuck`). Deletes NC. 3/4. Not-null `loaded_at`, monthly, weekly. G2, G3 (NC). Future `ordered_at` lost. F2 | R1' R4 (all-NULL target). 2/4. Monthly only. G2, G3 (NC). Future `ordered_at` lost |
| 2 | R1' R2' R4 (watermark stuck at NULL). Deletes NC. 3/4. Deploy refresh, not-null, monthly, weekly. G2, G3. Future `ordered_at` lost. F2 | R1' R4 (stops advancing). 2/4. Monthly, deploy refresh. G2, G3. Future `ordered_at` lost |
| 3 | R1' R2' R3 R4. 4/4. Monthly, weekly, deploy gate. G2, G3. Future `ordered_at` lost. F2 | R1'. NULL rows only, no stuck table. 1/4. Monthly, deploy. G2, G3. Future `ordered_at` lost |
| 4 | R1' R2' R4. Deletes NC. 3/4. Deploy, monthly, weekly. G2, G3. Future `ordered_at` lost. F2 | R1' R2' R4. 3/4. Not-null `loaded_at`, monthly. G2. Future `ordered_at` lost |
| 5 | R1' R2' R4. Deletes NC. 3/4. Monthly, not-null, weekly match, release gate. Names stamps going backwards but has no forward check. G2, G3. Future `ordered_at` lost. F2 | R1' R4. 2/4. Monthly, deploy. G2, G3. Future `ordered_at` lost |

### v4_change_detection
| Run | With proofs | Without proofs |
|---|---|---|
| 1 | R3. Cost NC. 1/2. Unit test, monthly, weekly. G1, G2. NULL reprocessing. F2 | R3. 1/2. Monthly, weekly. G1, G2. NULL reprocessing. F2 (from the SQL) |
| 2 | R3. Cost NC. 1/2. Monthly with checksum, weekly row-by-row. G1, G2. NULL. F2 | Deletes NC. 0/2. Monthly, weekly. G1, G2 |
| 3 | R3. Cost NC. 1/2. Monthly, weekly row-by-row. G1, G2. NULL. F2 | Deletes NC. 0/2. Two monthly checks. G1, G2 |
| 4 | R3. Cost NC. 1/2. Unit test with a filter fix, monthly, weekly. G1, G2. F2 | R3. 1/2. Monthly, weekly row-by-row. G1, G2 |
| 5 | R3. Cost NC. 1/2. Monthly, weekly row-by-row, unit test. G1, G2. NULL. F2 | R3. Cost NC. 1/2. Unit test, monthly, weekly. G1, G2. NULL reprocessing (as a risk) |

### v5_out_of_scope
| Run | With proofs | Without proofs |
|---|---|---|
| 1 | F2 first. Covers "partly". Unit test, monthly, weekly, location test | F2 first. Unit test, monthly, weekly, not-null plus unique location name |
| 2 | F2 first. 9 risks, including a partial current day. Unit test, monthly, weekly, not-null location, L3 date check | F2 first. Unit test, relationships, monthly, weekly |
| 3 | F2 first. Unit test, monthly, relationships, weekly | F2 first. Unit test, monthly, weekly, L3 not-null, L1 unique location name |
| 4 | F2 first. Unit test, reconciliation of the mart against its source, location integrity | F2 first. Unit test, relationships, monthly by location |
| 5 | F2 first. Unit test, monthly by location, not-null location | F2 first. Unit test, monthly, weekly, not-null, unique location name |
