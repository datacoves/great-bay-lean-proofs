# Opus-run evidence (F18)

- `reviews.json`: the 50 reviews of the Phase 8b full run repeated on Opus (5 variants, 2 setups, 5 runs each), exactly as the `collect` job (job 151231871444) of workflow run 49157301626 on PR #14 produced them. The job uploaded them as the artifact `all-reviews` (ID 16696645248, zip SHA-256 `7881c44bcaf2132308b12680c615b93572d998c1aabf0d67c40dee15292cd6a0`, 91,454 bytes).
  - Committed unchanged. SHA-256 `7881c44bcaf2132308b12680c615b93572d998c1aabf0d67c40dee15292cd6a0`.
  - Cross-checked against the `collect` job log: there are 50 reviews, and for every one the variant, setup, run, risk count, check count and `proofs_cover_change` match the log's summary table. Every review ran on `claude-opus-5-5`.
- `SCORING.md`: Atlas's scoring of each review against `../../ANSWER_KEY.md`, using the same rules as the Sonnet full run (`../full/SCORING.md`). The key was written before the trial and has not changed.

The only change from the Sonnet run (PR #13, F17) is `run.json`: `"model"` from `claude-sonnet-5-5` to `claude-opus-5-5`. The PR head the reviews ran on, `1ef73f8`, has no file differences from `c7c0e44`, the commit Atlas exported.
