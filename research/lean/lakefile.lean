import Lake
open Lake DSL

package greatbay where

require batteries from git
  "https://github.com/leanprover-community/batteries" @ "v4.15.0"

@[default_target]
lean_lib GreatBay where

lean_exe conform where
  root := `Main

lean_exe conformJ where
  root := `MainJ

lean_exe conformC where
  root := `MainC
