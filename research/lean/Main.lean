import GreatBay.Incremental

/-!
# Conformance reference (Phase 5)

Runs the same `incRun` definition the Phase 4 theorems are about over a sequence of
source snapshots, and prints the target table after every run.

Input (a file named as the only argument):
```
<L>            -- lookback, same time unit as the rows
S              -- start of snapshot 0 (the source at the first dbt run)
<id> <t> <amt> -- one row per order
S              -- start of snapshot 1
...
```
The first run is dbt's initial build (the table does not exist yet), so its result
is snapshot 0 itself. Every later run is `incRun L previous snapshot`.

Output: `R <k>` then the rows of the target after run k, sorted by id.
-/

open GreatBay

def parseRow (s : String) : Except String Row :=
  match (s.splitOn " ").filter (· ≠ "") with
  | [a, b, c] =>
    match a.toNat?, b.toNat?, c.toNat? with
    | some i, some t, some m => .ok ⟨i, t, m⟩
    | _, _, _ => .error s!"not three numbers: {s}"
  | _ => .error s!"not three fields: {s}"

def parseInput (txt : String) : Except String (Nat × List Table) := do
  let lines := ((txt.splitOn "\n").map String.trim).filter (· ≠ "")
  match lines with
  | [] => throw "empty input"
  | l :: rest =>
    let some L := l.toNat? | throw s!"bad lookback: {l}"
    let mut snaps : Array Table := #[]
    let mut cur : Option Table := none
    for ln in rest do
      if ln == "S" then
        if let some c := cur then snaps := snaps.push c
        cur := some []
      else
        let r ← parseRow ln
        match cur with
        | none => throw "row before the first S"
        | some c => cur := some (c ++ [r])
    if let some c := cur then snaps := snaps.push c
    return (L, snaps.toList)

def runAll (L : Nat) : List Table → List Table
  | [] => []
  | s0 :: rest =>
    (rest.foldl (fun (acc : Array Table) s => acc.push (incRun L acc.back! s)) #[s0]).toList

def insertById (r : Row) : List Row → List Row
  | [] => [r]
  | x :: xs => if r.id ≤ x.id then r :: x :: xs else x :: insertById r xs

def sortById (t : Table) : Table := t.foldr insertById []

def main (args : List String) : IO UInt32 := do
  let [path] := args | IO.eprintln "usage: conform <input file>"; return 2
  let txt ← IO.FS.readFile path
  match parseInput txt with
  | .error e => IO.eprintln e; return 1
  | .ok (L, snaps) =>
    let mut k := 0
    for t in runAll L snaps do
      IO.println s!"R {k}"
      for r in sortById t do
        IO.println s!"{r.id} {r.t} {r.amt}"
      k := k + 1
    return 0
