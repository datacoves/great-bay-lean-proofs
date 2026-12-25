import GreatBay.Corrected

/-!
# Duplicates removed at L1 (Phase 10a)

The independent review (research/REVIEW.md): "assume duplicates get loaded". The corrected model's
assumption 5 ("one row per order") therefore cannot be left to the loader. This file moves
it into the model: the L1 inlet keeps, for each order, only its latest load.

In dbt (`inlet_orders`):

    qualify row_number() over (partition by order_id order by loaded_at desc) = 1

plus a test that no order has two *different* rows with the same `loaded_at` (a
conflicting tie, which the loader has to resolve; exact copies are harmless).

Main results:
* `latest_nodup`: after `latest`, one row per order, always.
* `latest_iff`: with no conflicting ties, a row is kept exactly when it is in the raw table
  and no row of the same order was loaded later. This is what the `qualify` computes.
* `mem_ids_latest`: no order is lost or invented.
* `corrected_always_dedup`: the corrected model's main theorem with assumption 5 for orders
  discharged. When every load's orders go through `latest`, the table equals a full
  refresh after every run under assumptions 1 to 4 alone.

A replayed or re-sent order is then harmless, and a correction that arrives as a new row
(instead of an update in place) is picked up, provided its `loaded_at` is later
(assumption 1).
-/

namespace GreatBay
namespace Corrected

/-- Add one raw row to the rows kept so far: it replaces the kept row of the same order
when it was loaded at or after it. -/
def keep (o : Order) : List Order → List Order
  | [] => [o]
  | x :: xs =>
    if x.id = o.id then (if x.la ≤ o.la then o :: xs else x :: xs)
    else x :: keep o xs

/-- The L1 deduplication: for each order, the row with the latest `loaded_at`. -/
def latest (raw : List Order) : List Order := raw.foldr keep []

def oids (s : List Order) : List Nat := s.map Order.id

theorem mem_oids_keep (o : Order) (xs : List Order) (i : Nat) :
    i ∈ oids (keep o xs) ↔ i = o.id ∨ i ∈ oids xs := by
  induction xs with
  | nil => simp [keep, oids]
  | cons x xs ih =>
    unfold keep
    by_cases hx : x.id = o.id
    · by_cases hl : x.la ≤ o.la
      · simp only [hx, hl, if_true, oids, List.map_cons, List.mem_cons] at ih ⊢
        constructor
        · rintro (h | h)
          · exact Or.inl h
          · exact Or.inr (Or.inr h)
        · rintro (h | h | h)
          · exact Or.inl h
          · exact Or.inl h
          · exact Or.inr h
      · simp only [hx, hl, if_true, if_false, oids, List.map_cons, List.mem_cons] at ih ⊢
        constructor
        · rintro (h | h)
          · exact Or.inr (Or.inl h)
          · exact Or.inr (Or.inr h)
        · rintro (h | h | h)
          · exact Or.inl h
          · exact Or.inl h
          · exact Or.inr h
    · simp only [hx, if_false, oids, List.map_cons, List.mem_cons] at ih ⊢
      rw [ih]
      constructor <;> intro h <;> rcases h with h | h | h <;> simp [h]

theorem keep_nodup (o : Order) (xs : List Order) (h : (oids xs).Nodup) :
    (oids (keep o xs)).Nodup := by
  induction xs with
  | nil => simp [keep, oids]
  | cons x xs ih =>
    have h' := List.nodup_cons.1 (by simpa only [oids, List.map_cons] using h)
    unfold keep
    by_cases hx : x.id = o.id
    · by_cases hl : x.la ≤ o.la
      · simp only [hx, hl, if_true]
        simpa [oids, ← hx] using h
      · simp only [hx, hl, if_true, if_false]
        exact h
    · simp only [hx, if_false]
      have ih' := ih (by simpa [oids] using h'.2)
      simp only [oids, List.map_cons, List.nodup_cons]
      refine ⟨?_, by simpa [oids] using ih'⟩
      intro hm
      have := (mem_oids_keep o xs x.id).1 (by simpa [oids] using hm)
      rcases this with h1 | h1
      · exact hx h1
      · exact h'.1 (by simpa [oids] using h1)

theorem keep_mem (o : Order) (xs : List Order) (r : Order) (hr : r ∈ keep o xs) :
    r = o ∨ r ∈ xs := by
  induction xs with
  | nil => simpa [keep] using hr
  | cons x xs ih =>
    unfold keep at hr
    by_cases hx : x.id = o.id
    · by_cases hl : x.la ≤ o.la
      · simp only [hx, hl, if_true, List.mem_cons] at hr
        rcases hr with h | h
        · exact Or.inl h
        · exact Or.inr (List.mem_cons_of_mem _ h)
      · simp only [hx, hl, if_true, if_false] at hr
        exact Or.inr hr
    · simp only [hx, if_false, List.mem_cons] at hr
      rcases hr with h | h
      · exact Or.inr (h ▸ List.mem_cons_self _ _)
      · rcases ih h with h1 | h1
        · exact Or.inl h1
        · exact Or.inr (List.mem_cons_of_mem _ h1)

/-- Every row `keep` returns was loaded at or after every other row of its order. -/
theorem keep_max (o : Order) (xs : List Order) (hn : (oids xs).Nodup)
    (hxs : ∀ r ∈ xs, ∀ y ∈ xs, y.id = r.id → y.la ≤ r.la) :
    ∀ r ∈ keep o xs, ∀ y ∈ o :: xs, y.id = r.id → y.la ≤ r.la := by
  induction xs with
  | nil =>
    intro r hr y hy _
    simp [keep] at hr
    simp at hy
    subst hr; subst hy; exact Nat.le_refl _
  | cons x xs ih =>
    have hn' := List.nodup_cons.1 (by simpa only [oids, List.map_cons] using hn)
    have notin : ∀ y ∈ xs, y.id ≠ x.id := by
      intro y hy he
      exact hn'.1 (he ▸ List.mem_map_of_mem _ hy)
    intro r hr y hy hid
    unfold keep at hr
    by_cases hx : x.id = o.id
    · by_cases hl : x.la ≤ o.la
      · simp only [hx, hl, if_true, List.mem_cons] at hr
        simp only [List.mem_cons] at hy
        rcases hr with hr | hr
        · rw [hr] at hid ⊢
          rcases hy with hy | hy | hy
          · rw [hy]; exact Nat.le_refl _
          · rw [hy]; exact hl
          · exact absurd (hid.trans hx.symm) (notin y hy)
        · rcases hy with hy | hy | hy
          · rw [hy] at hid
            exact absurd (hid.symm.trans hx.symm) (notin r hr)
          · rw [hy] at hid
            exact absurd hid.symm (notin r hr)
          · exact hxs r (List.mem_cons_of_mem _ hr) y (List.mem_cons_of_mem _ hy) hid
      · simp only [hx, hl, if_true, if_false] at hr
        simp only [List.mem_cons] at hy
        rcases hy with rfl | rfl | hy
        · rcases List.mem_cons.1 hr with rfl | hr
          · omega
          · exact absurd (hid.symm.trans hx.symm) (notin r hr)
        · exact hxs r hr y (List.mem_cons_self _ _) hid
        · exact hxs r hr y (List.mem_cons_of_mem _ hy) hid
    · simp only [hx, if_false, List.mem_cons] at hr
      have ihx := ih (by simpa [oids] using hn'.2)
        (fun r hr y hy h => hxs r (List.mem_cons_of_mem _ hr) y (List.mem_cons_of_mem _ hy) h)
      simp only [List.mem_cons] at hy
      rcases hr with rfl | hr
      · rcases hy with rfl | rfl | hy
        · exact absurd hid.symm hx
        · exact Nat.le_refl _
        · exact absurd hid (notin y hy)
      · rcases hy with rfl | rfl | hy
        · exact ihx r hr y (List.mem_cons_self _ _) hid
        · rcases keep_mem o xs r hr with rfl | h
          · exact absurd hid hx
          · exact absurd hid.symm (notin r h)
        · exact ihx r hr y (List.mem_cons_of_mem _ hy) hid

theorem latest_nodup (raw : List Order) : (oids (latest raw)).Nodup := by
  induction raw with
  | nil => simp [latest, oids]
  | cons a raw ih => exact keep_nodup a _ ih

theorem mem_ids_latest (raw : List Order) (i : Nat) :
    i ∈ oids (latest raw) ↔ i ∈ oids raw := by
  induction raw with
  | nil => simp [latest, oids]
  | cons a raw ih =>
    show i ∈ oids (keep a (latest raw)) ↔ _
    rw [mem_oids_keep, ih]
    simp [oids]

theorem latest_mem (raw : List Order) (r : Order) (hr : r ∈ latest raw) : r ∈ raw := by
  induction raw with
  | nil => simp [latest] at hr
  | cons a raw ih =>
    rcases keep_mem a _ r hr with rfl | h
    · exact List.mem_cons_self _ _
    · exact List.mem_cons_of_mem _ (ih h)

/-- No row of the same order was loaded later than the row kept. -/
theorem latest_max (raw : List Order) :
    ∀ r ∈ latest raw, ∀ y ∈ raw, y.id = r.id → y.la ≤ r.la := by
  induction raw with
  | nil => simp [latest]
  | cons a raw ih =>
    intro r hr y hy hid
    have hk := keep_max a (latest raw) (latest_nodup raw)
      (fun r hr y hy h => ih r hr y (latest_mem raw y hy) h) r hr
    rcases List.mem_cons.1 hy with rfl | hy
    · exact hk y (List.mem_cons_self _ _) hid
    · -- y is in raw; the kept row of y's order in `latest raw` bounds it
      have : y.id ∈ oids (latest raw) := (mem_ids_latest raw y.id).2 (List.mem_map_of_mem _ hy)
      obtain ⟨z, hz, hzid⟩ := List.mem_map.1 this
      exact Nat.le_trans (ih z hz y hy hzid.symm) (hk z (List.mem_cons_of_mem _ hz) (hzid.trans hid))

/-- The loader's promise the `qualify` needs: two rows of one order loaded at the same time
are identical (exact copies are fine; different versions with the same stamp are not). -/
def NoConflict (raw : List Order) : Prop :=
  ∀ a ∈ raw, ∀ b ∈ raw, a.id = b.id → a.la = b.la → a = b

/-- **What the L1 deduplication keeps.** With no conflicting ties, a row is kept exactly when
it is in the raw table and no row of its order was loaded later: the latest load per order,
which is what `row_number() ... order by loaded_at desc = 1` selects. -/
theorem latest_iff (raw : List Order) (hc : NoConflict raw) (r : Order) :
    r ∈ latest raw ↔ r ∈ raw ∧ ∀ y ∈ raw, y.id = r.id → y.la ≤ r.la := by
  constructor
  · intro hr
    exact ⟨latest_mem raw r hr, latest_max raw r hr⟩
  · rintro ⟨hr, hmax⟩
    obtain ⟨z, hz, hzid⟩ := List.mem_map.1 ((mem_ids_latest raw r.id).2 (List.mem_map_of_mem _ hr))
    have h1 := latest_max raw z hz r hr hzid.symm
    have h2 := hmax z (latest_mem raw z hz) hzid
    have : z = r := hc z (latest_mem raw z hz) r hr hzid (Nat.le_antisymm h2 h1)
    exact this ▸ hz

theorem keys_build (os : List Order) (its : List Item) (h : History) :
    keys Out.id (build os its h) = oids os := by
  simp [keys, build, oids, enrich, Function.comp_def]

/-- A load whose orders went through the L1 deduplication. -/
def dedupS (raw : List Order) (its : List Item) (h : History) : State :=
  { os := latest raw, its := its, h := h }

/-- **The corrected model with duplicates removed at L1.** Assumption 5 is no longer an
assumption for orders: it is discharged by `latest_nodup`. Start from an empty table; after
any sequence of loads, each deduplicated at L1, in which each step meets assumptions 1 to 4
(`Load`), the table equals a full refresh of the latest load. -/
theorem corrected_always_dedup (raw : List (List Order × List Item × History))
    (s : List Order × List Item × History)
    (hc : List.Chain LoadS (dedupS s.1 s.2.1 s.2.2) (raw.map fun x => dedupS x.1 x.2.1 x.2.2)) :
    ∀ r, r ∈ runAll [] (dedupS s.1 s.2.1 s.2.2 :: raw.map fun x => dedupS x.1 x.2.1 x.2.2) ↔
      r ∈ buildS ((raw.map fun x => dedupS x.1 x.2.1 x.2.2).getLastD (dedupS s.1 s.2.1 s.2.2)) := by
  apply corrected_always _ _ _ hc
  intro x hx
  simp only [List.mem_cons, List.mem_map] at hx
  rcases hx with rfl | ⟨y, _, rfl⟩
  · simp only [buildS, dedupS, keys_build]; exact latest_nodup _
  · simp only [buildS, dedupS, keys_build]; exact latest_nodup _

/-! ## Examples (checked by evaluation)

A replayed order (an exact copy, reloaded later) and a correction that arrives as a new row
both leave one row: the latest. -/

def rA : Order := ⟨1, 1000, 1802, 1, 1⟩
def rA' : Order := ⟨1, 1000, 2438, 1, 2⟩   -- order 1 corrected, sent again in load 2
def rB : Order := ⟨2, 1010, 1700, 1, 1⟩

theorem replay_one_row : latest [rB, rA, rB] = [rB, rA] := by decide
theorem correction_latest : latest [rA', rB, rA] = [rA', rB] := by decide

end Corrected
end GreatBay
