import GreatBay.Assumptions

/-!
# Row-hash fingerprints (Phase 9b, Experiment 12)

`deleted_kept` (F13) shows no incremental filter removes a hard delete, so it has to
be detected after the run. Experiment 12 compares a *fingerprint* of `orders` with
one of `inlet_orders`: the row count and the sum of a per-row hash. This file says
exactly what that comparison guarantees.

Generic over the row type `α` and the hash `h : α → Nat`. Tables are lists, compared
as multisets (`List.Perm`): a full refresh equals the target when the two are
permutations of each other.

* `fp_perm`: same rows, same fingerprint. The check never raises a false alarm.
* `extra_rows_caught`, `missing_rows_caught`: rows the source no longer has (hard
  deletes), or rows it has that the target lacks (dropped late orders), with nothing
  else wrong, change the count. Caught whatever the hash.
* `swap_caught`: one row replaced by another (a delete hidden by a late order, or a
  correction ignored) is caught exactly when the two rows hash differently.
* `two_swaps_can_cancel`: two such replacements can cancel when the hash sums agree.
  This is the residual risk. It is not proved away: for a 64-bit hash that behaves
  like a random function, the chance is about 2⁻⁶⁴ per comparison. That is the
  assumption (H1) the experiment states, the same kind of assumption every
  checksum makes.
-/

namespace GreatBay.Fingerprint

variable {α : Type}

/-- Sum of the hashes of a table. -/
def hsum (h : α → Nat) : List α → Nat
  | [] => 0
  | x :: xs => h x + hsum h xs

/-- The fingerprint: row count and hash sum. -/
def fp (h : α → Nat) (t : List α) : Nat × Nat := (t.length, hsum h t)

theorem hsum_append (h : α → Nat) (s t : List α) : hsum h (s ++ t) = hsum h s + hsum h t := by
  induction s with
  | nil => simp [hsum]
  | cons x xs ih => simp [hsum, ih, Nat.add_assoc]

theorem hsum_perm (h : α → Nat) {s t : List α} (p : s.Perm t) : hsum h s = hsum h t := by
  induction p with
  | nil => rfl
  | cons x _ ih => simp [hsum, ih]
  | swap x y l => simp [hsum]; omega
  | trans _ _ ih1 ih2 => exact ih1.trans ih2

/-- Same rows, same fingerprint: no false alarms. -/
theorem fp_perm (h : α → Nat) {s t : List α} (p : s.Perm t) : fp h s = fp h t := by
  simp [fp, p.length_eq, hsum_perm h p]

/-- The target holds every source row plus at least one extra (hard deletes kept,
F13): the counts differ, so the check fails, whatever the hash. -/
theorem extra_rows_caught (h : α → Nat) (src extra tgt : List α)
    (p : tgt.Perm (src ++ extra)) (hne : extra ≠ []) : fp h tgt ≠ fp h src := by
  intro e
  have hl := congrArg Prod.fst e
  simp only [fp, p.length_eq, List.length_append] at hl
  cases extra with
  | nil => exact hne rfl
  | cons _ _ => simp at hl

/-- The source holds every target row plus at least one more (orders dropped by the
watermark, F1, F5): caught, whatever the hash. -/
theorem missing_rows_caught (h : α → Nat) (tgt missing src : List α)
    (p : src.Perm (tgt ++ missing)) (hne : missing ≠ []) : fp h tgt ≠ fp h src :=
  fun e => extra_rows_caught h tgt missing src p hne e.symm

/-- One row in the target where the source has another, everything else equal: a
delete hidden by a late order of the same amount (Experiment 12's
`edge_delete_hidden_by_late`), or an ignored correction (F7). Caught exactly when
the two rows hash differently. -/
theorem swap_caught (h : α → Nat) (rest : List α) (x y : α) {tgt src : List α}
    (pt : tgt.Perm (x :: rest)) (ps : src.Perm (y :: rest)) :
    fp h tgt ≠ fp h src ↔ h x ≠ h y := by
  rw [fp_perm h pt, fp_perm h ps]
  simp [fp, hsum]

/-- The residual risk: two replacements whose hashes add up the same. Rows 1 and 4
kept, rows 2 and 3 in the source; with `h = id`, both sums are 5. -/
theorem two_swaps_can_cancel :
    fp (fun n : Nat => n) [1, 4] = fp (fun n => n) [2, 3] ∧ ¬ ([1, 4] : List Nat).Perm [2, 3] := by
  refine ⟨by decide, ?_⟩
  intro p
  have : (1 : Nat) ∈ [2, 3] := p.subset (by simp)
  simp at this

/-- Buckets (per month): if every bucket's fingerprint matches, so does the whole
table's, so a table-level mismatch always shows up in at least one bucket. -/
theorem bucket_sum (h : α → Nat) (b : List (List α)) :
    hsum h b.flatten = (b.map (hsum h)).foldr (· + ·) 0 := by
  induction b with
  | nil => rfl
  | cons x xs ih => simp [List.flatten, hsum_append, ih]

end GreatBay.Fingerprint
