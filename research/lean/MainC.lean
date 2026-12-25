import GreatBay.Corrected

/-!
# Conformance reference for the corrected model (Phase 9, Experiment 11)

Runs `Corrected.incRun`, the definition `corrected_always` is about, over a sequence of
source snapshots, and prints the target after every run, then a full refresh (`build`) of
the same snapshot. Input:
```
S                         -- start of a snapshot (the whole state at one dbt run)
O <id> <t> <amt> <loc> <loaded_at>
I <order id> <sku> <loaded_at>
P <sku> <from> <price>    -- one line per version of the product (dbt snapshot)
N <loc> <from> <name>     -- one line per version of the location
```
The dimensions at time `t` are, per key, the version with the latest `from ≤ t` (what the
as-of join in dbt reads). A missing product or location gives price 0 / name 0.
Output per run `k`: `R <k>` then the incremental table, `F <k>` then the full refresh, one
row per order sorted by id: `<id> <t> <amt> <items> <subtotal or -> <name> <loaded_at>`.
-/

open GreatBay (Dims)
open GreatBay.Corrected

structure Snap where
  os  : List Order := []
  its : List Item := []
  ps  : List (Nat × Nat × Nat) := []   -- sku, from, price
  ns  : List (Nat × Nat × Nat) := []   -- loc, from, name

/-- The version in effect at `t`: the latest `from ≤ t`. -/
def asOf (vs : List (Nat × Nat × Nat)) (k t : Nat) : Nat :=
  let best := vs.foldl (fun (acc : Option (Nat × Nat)) (v : Nat × Nat × Nat) =>
    if v.1 = k ∧ v.2.1 ≤ t then
      match acc with
      | none => some (v.2.1, v.2.2)
      | some (f, x) => if f ≤ v.2.1 then some (v.2.1, v.2.2) else some (f, x)
    else acc) none
  match best with
  | some (_, x) => x
  | none => 0

def Snap.hist (s : Snap) : History := fun t =>
  { price := fun k => asOf s.ps k t, name := fun l => asOf s.ns l t }

def nums (fs : List String) : Except String (List Nat) :=
  fs.mapM (fun f => match f.toNat? with | some n => .ok n | none => .error s!"not a number: {f}")

def addLine (s : Snap) (ln : String) : Except String Snap := do
  match (ln.splitOn " ").filter (· ≠ "") with
  | "O" :: rest => match ← nums rest with
    | [i, t, a, l, la] => return { s with os := s.os ++ [⟨i, t, a, l, la⟩] }
    | _ => throw s!"bad O line: {ln}"
  | "I" :: rest => match ← nums rest with
    | [o, k, la] => return { s with its := s.its ++ [⟨o, k, la⟩] }
    | _ => throw s!"bad I line: {ln}"
  | "P" :: rest => match ← nums rest with
    | [k, f, p] => return { s with ps := s.ps ++ [(k, f, p)] }
    | _ => throw s!"bad P line: {ln}"
  | "N" :: rest => match ← nums rest with
    | [l, f, n] => return { s with ns := s.ns ++ [(l, f, n)] }
    | _ => throw s!"bad N line: {ln}"
  | _ => throw s!"bad line: {ln}"

def parseInput (txt : String) : Except String (List Snap) := do
  let lines := ((txt.splitOn "\n").map String.trim).filter (· ≠ "")
  let mut snaps : Array Snap := #[]
  let mut cur : Option Snap := none
  for ln in lines do
    if ln == "S" then
      if let some c := cur then snaps := snaps.push c
      cur := some {}
    else
      match cur with
      | none => throw "line before the first S"
      | some c => cur := some (← addLine c ln)
  if let some c := cur then snaps := snaps.push c
  return snaps.toList

def insertById (r : Out) : List Out → List Out
  | [] => [r]
  | x :: xs => if r.id ≤ x.id then r :: x :: xs else x :: insertById r xs

def printTable (tag : String) (k : Nat) (t : List Out) : IO Unit := do
  IO.println s!"{tag} {k}"
  for r in t.foldr insertById [] do
    let st := match r.subtotal with | some v => toString v | none => "-"
    IO.println s!"{r.id} {r.t} {r.amt} {r.items} {st} {r.name} {r.la}"

def main (args : List String) : IO UInt32 := do
  let [path] := args | IO.eprintln "usage: conformC <input file>"; return 2
  let txt ← IO.FS.readFile path
  match parseInput txt with
  | .error e => IO.eprintln e; return 1
  | .ok snaps =>
    let mut tgt : List Out := []
    let mut k := 0
    for s in snaps do
      tgt := incRun tgt s.os s.its s.hist
      printTable "R" k tgt
      printTable "F" k (build s.os s.its s.hist)
      k := k + 1
    return 0
