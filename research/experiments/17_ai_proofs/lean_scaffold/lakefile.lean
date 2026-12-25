import Lake
open Lake DSL

-- Experiment 17: the empty Lean project the CI prover works in.
package proof where

require batteries from git
  "https://github.com/leanprover-community/batteries" @ "v4.15.0"

@[default_target]
lean_lib Proof where
