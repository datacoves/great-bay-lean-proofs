# Data quality checks we use, by layer

This is the team's menu of checks (from the Datacoves onboarding deck, "Data Quality Checks by Layer"). Pick from it when it fits, and recommend checks that are not on it when it does not.

Layers: L0 Raw (data as delivered by the loader), L1 Inlets (one cleaned view per raw table), L2 Bays (reusable facts and dimensions, incremental models for large tables), L3 Coves (business-ready marts).

## Within the layer

- **L0 Raw:** missed SLA; missed files; missing or new columns; invalid API keys or passwords; row or size anomalies; load timestamps only move forward.
- **L1 Inlets:** duplicate rows; data integrity (nulls, accepted values, uniqueness, accepted range); value anomalies.
- **L2 Bays:** fan outs; referential integrity; incorrect logic (unit tests for the cases you know); incremental models keep advancing (rows > 0, newest date moves forward); newest date matches the layer below.
- **L3 Coves:** KPI range; anomalies; trends; incorrect aggregation (unit tests).

## Across layers

- Incremental models still match the layer below: row counts and totals by month (every run). Shows which month is off.
- Full match row by row in both directions, or a full refresh (weekly). Finds and repairs late, corrected and deleted rows.

## When a check fails

Decide whether it blocks or warns, and who is told. A failed check skips the models downstream, which then go stale until someone notices.

## Cost

Tests cost time and money on every run. A cheap aggregate check on this project takes about 80 ms; a row-by-row comparison of `orders` with its source takes about 1.2 s; a full refresh about 4 s. Cover each risk once, in the cheapest layer that catches it, and do not add a check for something an existing test already covers.
