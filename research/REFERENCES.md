# References (Phase 1 literature review)

_Last updated 2026-12-11. Searched on the open web by Atlas; sources read through search-engine extracts, not full texts, unless stated._

Each claim carries one label:

- **Found**: the source says it.
- **Inferred**: our conclusion from the sources, not stated by them.
- **Unknown**: not established; needs more reading or an experiment.

## Summary

| Question | Answer | Label |
|---|---|---|
| Has anyone proved "incremental result equals full recomputation" in Lean? | Yes, for DBSP's stream model of incremental view maintenance. | Found |
| Has anyone done it for a dbt watermark-style incremental model? | Not in what we searched. | Unknown (absence in a small search is weak evidence) |
| Can existing SQL equivalence provers check our property directly? | Not directly: they compare two queries, while our property is about a stateful model run repeatedly against a growing source. | Inferred |
| Is the conventional fix (lookback window plus periodic full refresh) the practitioner consensus? | Yes, across several practitioner guides. | Found (secondary sources) |
| Is verifying AI-written SQL solved? | Partly. One production-optimizer approach verifies about 37% of LLM rewrites in its evaluation. | Found |

## 1. Incremental view maintenance, formally

**DBSP** (Budiu, McSherry and others; VLDB 2023, extended 2025).
- Found: defines the incremental version of a query and gives an algorithm for maintaining views incrementally; all results were formalized and checked in the Lean proof assistant, in about 5K lines of Lean. Source: https://www.vldb.org/pvldb/vol16/p1601-budiu.pdf, https://arxiv.org/abs/2203.16684
- Found: the formalization is public. Source: https://github.com/tchajed/database-stream-processing-theory
- Found: a 2026 paper cites it as "DBSP Lean 3 Formalization". Source: https://arxiv.org/pdf/2610.00530
- Inferred: DBSP's correctness criterion (the maintained view equals the query applied to the whole database) is the same property we want for `orders`: incremental build equals full refresh.
- Inferred: DBSP proves this for changes it is given (inserts and deletes as weighted deltas). A dbt watermark filter does not receive changes; it guesses them from `max(ordered_at)`. F1, F5 and F7 are exactly the cases where that guess is wrong. So our property is not DBSP's theorem; it is the question of whether the watermark filter computes the right delta.
- Unknown: whether the formalization is Lean 3 or Lean 4 today, and whether any of it can be reused under Lean 4.15. Check before Phase 4.

## 2. SQL query equivalence provers

**Cosette** (Chu, Wang, Weitz, Cheung; CIDR 2017).
- Found: first automated solver for SQL query equivalence; the general problem is undecidable. Source: https://www.cidrdb.org/cidr2017/papers/p51-chu-cidr17.pdf
- Found: does not support null values, intersection, difference, arithmetic or string operations. Source: https://arxiv.org/pdf/2405.03057
- Inferred: arithmetic (order totals) and nulls (F4, orders without items) both matter here, so Cosette could not express our model.

**UDP** (Chu, Murphy, Roesch, Cheung, Suciu; VLDB 2018).
- Found: implemented in Lean; sound in general, complete for unions of conjunctive queries under set or bag semantics. Source: https://arxiv.org/pdf/1802.02229

**SeQLean / LeanDatabase** (2026).
- Found: turns SQL query equivalence into a machine-checked proof obligation in Lean, with three outcomes: a proof for every database of the schema, a counterexample, or no verdict. Source: https://arxiv.org/html/2611.33181
- Found: the companion repository models relations as finite sets (set semantics). Source: https://github.com/siddhartha-gadgil/LeanDatabase
- Inferred: set semantics is a mismatch for revenue sums, where duplicate rows change the answer. Any model we build needs bag semantics or a proof that keys are unique.

**Other Lean SQL work found, not yet read:** `sql_equiv` (https://github.com/evelynmitchell/sql_equiv), Datadog's `sqleq` with a Lean axis (https://github.com/datadog-labs/sqleq).

- Inferred, for all of section 2: these tools prove two queries return the same rows. Our property has state (the existing table) and time (a sequence of runs). The closest fit is to state the model as a Lean function from (existing table, source) to new table, and prove the repeated application equals the full-refresh function under stated assumptions. That is the Phase 4 plan, and none of these tools does it for us.

## 3. Practitioner guidance on late-arriving data (secondary sources)

- Found: several guides recommend a lookback window, often 3 days or 24 to 72 hours. Sources: https://www.paradime.io/guides/dbt-incremental-models, https://adriennevermorel.com/articles/dbt-incremental-models/, https://blog.fintel-analytics.com/blog/dbt-incremental-models-strategy-when-and-how-to-use-them
- Found: one guide recommends sizing the window to cover 95 to 99% of observed late arrivals. Source: https://medium.com/@blakelassiter/dbt-incremental-models-the-4-components-most-teams-miss-78a8572511e8
- Found: guides pair the lookback with a periodic full refresh to close gaps outside the window. Source: https://blog.fintel-analytics.com/blog/dbt-incremental-models-strategy-when-and-how-to-use-them
- Inferred: this matches F5 (a 3-day lookback catches the 2-day order and misses the 11-day one) and F7 (it applies a 1.5-day correction and misses a 31-day one). The practitioner consensus accepts a known residual error; our experiments measure it.
- Unknown: what dbt Labs' own documentation says. Not checked yet.

## 4. Verifying AI-written SQL

- Found: QO-Verify (Narasayya and Chaudhuri, CIDR 2026) uses the SQL Server optimizer to check LLM-suggested rewrites and verified equivalence for about 37% of them (1,150+ of 3,100+). Sources: https://vldb.org/cidrdb/2026/leveraging-query-optimizers-to-verify-the-soundness-of-llm-based-query-rewrites-for-real-world-workloads.html, https://www.vldb.org/cidrdb/papers/2026/p33-narasayya.pdf
- Found: SeQLean adds an LLM-driven proof search tactic when its deterministic tactic fails. Source: https://arxiv.org/html/2611.33181
- Inferred: relevant to redesigning Phase 8. A fair comparison would ask whether an AI-written incremental model can be checked against the same Lean specification, not whether an AI "finds the bug".

## 5. Gaps in this review

- Property-based testing for SQL or dbt models: not yet searched.
- dbt Labs' official guidance on incremental models and microbatch: not yet read.
- Industrial reports of watermark bugs causing revenue errors: not yet searched. Needed before the blog makes any claim about how common F1 is.
- All sources were read through search extracts. Full texts of DBSP and SeQLean should be read before Phase 4.
