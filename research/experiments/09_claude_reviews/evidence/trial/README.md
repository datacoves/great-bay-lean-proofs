# Trial evidence

- `reviews.json`: the 10 trial reviews, exactly as produced by the `collect` job of workflow run 49142321757 (PR #12, head `b1382c1`) and uploaded as the artifact `all-reviews` (ID 16688641122, zip SHA-256 `ad8f49d38e3949cfc14db1ba34a8b437a5b9c5f16d87976e7dc73199fa13df38`).
  - Committed unchanged. SHA-256 `f7cf1f9cb85a733732d140375542ae5fcc1fada51874fc0fb36c2f067e793a68`.
  - Cross-checked against the `collect` job log: the same 10 reviews, with the same risk and check counts per review as its summary table, and the v3 to v5 text visible in the log matches.
- `SCORING.md`: Atlas's scoring of each review against `../../ANSWER_KEY.md`.

`b1382c1` (the PR head) has no file differences from `6bcae6b`, the commit Atlas exported for the change set.
