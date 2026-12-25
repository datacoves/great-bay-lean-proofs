# Full-run evidence

- `reviews.json`: the 50 reviews of the full run (5 variants, 2 setups, 5 runs each), exactly as produced by the `collect` job (job 151207559931) of workflow run 49151240506 on PR #13 (head `e6cc197`), and uploaded as the artifact `all-reviews` (ID 16692238891, zip SHA-256 `7f5d99a0614ce4d10010270708f564e177186a198584ff1a184e44056ea1d12d`).
  - Committed unchanged. SHA-256 `50203023fe7f7e5bea181e2b8a8cb38fca621775670dab2049e9d5ad4e89aab0`.
  - Cross-checked against the `collect` job log: 50 reviews, and for all 50 the same variant, setup, run, risk count, check count and `proofs_cover_change` as the log's summary table. Every review ran on `claude-sonnet-5-5`.
- `SCORING.md`: Atlas's scoring of each review against `../../ANSWER_KEY.md`, which was written before the trial and is not changed.

`e6cc197`, the PR head the reviews ran on, has no file differences from `08cd0c4`, the commit Atlas exported (only `run.json`, `runs_per_setup` 1 to 5).
