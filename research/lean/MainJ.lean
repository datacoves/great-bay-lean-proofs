import GreatBay.Joins

/-!
# Conformance reference for the joins (Phase 8c, Experiment 10)

Runs `incRunJ`, the definition `joined_run_correct_iff` is about, over a sequence of
source snapshots and prints the target after every run. Each snapshot holds the whole
state of the inputs at one dbt run:
```
<L>                   -- lookback, same time unit as the rows
S                     -- start of a snapshot
O <id> <t> <amt> <loc>
I <order id> <sku>
P <sku> <price>
N <loc> <name>
...
```
The first run is the initial build, so its result is `build` of snapshot 0. Every later
run is `incRunJ L previous ...`. Output: `R <k>`, then one row per order sorted by id:
`<id> <t> <amt> <items> <subtotal or -> <name>`. A product or location missing from the
lookups gets price 0 / name 0.
-/

open GreatBay

structure Snap where
  os  : List Order := []
  its : List Item := []
  ps  : List (Nat × Nat) := []
  ns  : List (Nat × Nat) := []

def look (l : List (Nat × Nat)) (k : Nat) : Nat :=
  match l.find? (·.1 = k) with
  | some (_, v) => v
  | none => 0

def Snap.dims (s : Snap) : Dims := { price := look s.ps, name := look s.ns }

def nums (fs : List String) : Except String (List Nat) :=
  fs.mapM (fun f => match f.toNat? with | some n => .ok n | none => .error s!"not a number: {f}")

def addLine (s : Snap) (ln : String) : Except String Snap := do
  match (ln.splitOn " ").filter (· ≠ "") with
  | "O" :: rest => match ← nums rest with
    | [i, t, a, l] => return { s with os := s.os ++ [⟨i, t, a, l⟩] }
    | _ => throw s!"bad O line: {ln}"
  | "I" :: rest => match ← nums rest with
    | [o, k] => return { s with its := s.its ++ [⟨o, k⟩] }
    | _ => throw s!"bad I line: {ln}"
  | "P" :: rest => match ← nums rest with
    | [k, p] => return { s with ps := s.ps ++ [(k, p)] }
    | _ => throw s!"bad P line: {ln}"
  | "N" :: rest => match ← nums rest with
    | [l, n] => return { s with ns := s.ns ++ [(l, n)] }
    | _ => throw s!"bad N line: {ln}"
  | _ => throw s!"bad line: {ln}"

def parseInput (txt : String) : Except String (Nat × List Snap) := do
  let lines := ((txt.splitOn "\n").map String.trim).filter (· ≠ "")
  match lines with
  | [] => throw "empty input"
  | l :: rest =>
    let some L := l.toNat? | throw s!"bad lookback: {l}"
    let mut snaps : Array Snap := #[]
    let mut cur : Option Snap := none
    for ln in rest do
      if ln == "S" then
        if let some c := cur then snaps := snaps.push c
        cur := some {}
      else
        match cur with
        | none => throw "line before the first S"
        | some c => cur := some (← addLine c ln)
    if let some c := cur then snaps := snaps.push c
    return (L, snaps.toList)

def runAll (L : Nat) : List Snap → List (List Out)
  | [] => []
  | s0 :: rest =>
    (rest.foldl (fun (acc : Array (List Out)) s => acc.push (incRunJ L acc.back! s.os s.its s.dims))
      #[build s0.os s0.its s0.dims]).toList

def insertById (r : Out) : List Out → List Out
  | [] => [r]
  | x :: xs => if r.id ≤ x.id then r :: x :: xs else x :: insertById r xs

def main (args : List String) : IO UInt32 := do
  let [path] := args | IO.eprintln "usage: conformJ <input file>"; return 2
  let txt ← IO.FS.readFile path
  match parseInput txt with
  | .error e => IO.eprintln e; return 1
  | .ok (L, snaps) =>
    let mut k := 0
    for t in runAll L snaps do
      IO.println s!"R {k}"
      for r in t.foldr insertById [] do
        let st := match r.subtotal with | some v => toString v | none => "-"
        IO.println s!"{r.id} {r.t} {r.amt} {r.items} {st} {r.name}"
      k := k + 1
    return 0
