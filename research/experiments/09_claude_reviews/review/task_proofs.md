## Proofs available for this repository

This repository has machine-checked Lean proofs about incremental models, in `review/proofs/` (start with `review/proofs/README.md`). CI checked them on this pull request: **all proofs passed**.

Use them:
- Say whether the changed model matches a case the proofs cover (for example a watermark filter, a lookback, a load-time stamp, change detection), and which theorem applies. Do not write new proofs.
- The proofs state exactly when an incremental run gives the same table as a full refresh, and list the assumptions they rely on. Turn each condition or assumption that this change could violate at run time into a risk, and recommend the check that watches it.
- If the change is not covered by the proofs, or only partly, say so plainly and review it without them.
