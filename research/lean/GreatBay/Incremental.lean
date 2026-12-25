import Batteries.Data.List.Perm

/-!
# Great Bay `orders`: incremental load vs full refresh

A model of the dbt model `transform/models/L2_bays/orders.sql`
(`materialized='incremental'`, `unique_key='order_id'`, filter
`ordered_at >= (select max(ordered_at) from {{ this }})`).

Scope and abstractions (stated, not hidden):
* A table is a list of rows. A source snapshot has at most one row per order id
  (a correction replaces the row; it does not add one).
* The per-row transform (cents to dollars, joins, subtotals) is the identity here.
  The same transform runs on both paths, so it cannot make them differ; it also
  means these theorems say nothing about whether the transform is right (F2).
* Orders are never deleted from the source.
* A run is what dbt-duckdb executes for `unique_key` (delete+insert, confirmed in the
  dbt log of Experiment 03): target rows whose id is in the new batch are deleted,
  then the batch is inserted; all other target rows are kept.
* SQL `x >= NULL` is not true, so on an empty target the watermark filter selects
  nothing (F8).
-/

namespace GreatBay

structure Row where
  id  : Nat   -- order_id
  t   : Nat   -- ordered_at, as a timestamp
  amt : Nat   -- order_total, in cents
deriving DecidableEq, Repr

abbrev Table := List Row

def ids (s : Table) : List Nat := s.map Row.id

/-- `select max(ordered_at) from {{ this }}`; `none` is SQL NULL. -/
def maxT : Table → Option Nat
  | [] => none
  | r :: rs =>
    match maxT rs with
    | none => some r.t
    | some m => some (max r.t m)

/-- The watermark filter with a lookback of `L` time units.
`L = 0` is the repository's model; `L = 3` days is the common fix (F5). -/
def passes (L : Nat) (w : Option Nat) (r : Row) : Bool :=
  match w with
  | none => false
  | some m => decide (m ≤ r.t + L)

/-- dbt-duckdb's delete+insert on `unique_key`. -/
def upsert (tgt delta : Table) : Table :=
  tgt.filter (fun r => !decide (r.id ∈ ids delta)) ++ delta

/-- One incremental run with an arbitrary row selector `p`. -/
def runWith (p : Row → Bool) (tgt src : Table) : Table :=
  upsert tgt (src.filter p)

/-- One incremental run of the repository's model (lookback `L`). -/
def incRun (L : Nat) (tgt src : Table) : Table :=
  runWith (passes L (maxT tgt)) tgt src

/-- The batch condition: every source row that is not already in the target,
exactly as it is now, is selected by the filter. New orders and corrected
orders both count. -/
def Covered (p : Row → Bool) (tgt src : Table) : Prop :=
  ∀ r ∈ src, r ∉ tgt → p r = true

/-- Two rows of a table with unique ids and the same id are the same row. -/
theorem eq_of_id : ∀ (s : Table), (ids s).Nodup →
    ∀ {a b : Row}, a ∈ s → b ∈ s → a.id = b.id → a = b
  | [], _, _, _, ha, _, _ => by simp at ha
  | x :: xs, h, a, b, ha, hb, e => by
    simp only [ids, List.map_cons, List.nodup_cons] at h
    obtain ⟨hx, hxs⟩ := h
    simp only [List.mem_cons] at ha hb
    rcases ha with rfl | ha <;> rcases hb with rfl | hb
    · rfl
    · exact absurd (by rw [e]; exact List.mem_map_of_mem Row.id hb) hx
    · exact absurd (by rw [← e]; exact List.mem_map_of_mem Row.id ha) hx
    · exact eq_of_id xs hxs ha hb e

theorem mem_ids {s : Table} {i : Nat} : i ∈ ids s ↔ ∃ r ∈ s, r.id = i := by
  simp [ids, List.mem_map]

/-- **Main theorem.** Assume the source has one row per order, the target has one
row per order, and no order was deleted. Then one incremental run produces exactly
the full-refresh table if and only if every new or changed source row passes the
filter. This holds for any filter, so it covers the watermark, the lookback and
any other selector. -/
theorem run_correct_iff (p : Row → Bool) (tgt src : Table)
    (hs : (ids src).Nodup) (ht : (ids tgt).Nodup)
    (hsub : ∀ r ∈ tgt, r.id ∈ ids src) :
    (∀ r, r ∈ runWith p tgt src ↔ r ∈ src) ↔ Covered p tgt src := by
  constructor
  · intro h r hr hnt
    have hm := (h r).2 hr
    simp only [runWith, upsert, List.mem_append, List.mem_filter] at hm
    rcases hm with ⟨hrt, _⟩ | ⟨_, hp⟩
    · exact absurd hrt hnt
    · exact hp
  · intro hcov r
    simp only [runWith, upsert, List.mem_append, List.mem_filter,
      Bool.not_eq_true', decide_eq_false_iff_not]
    constructor
    · rintro (⟨hrt, hnd⟩ | ⟨hrs, _⟩)
      · obtain ⟨r', hr's, hid⟩ := mem_ids.1 (hsub r hrt)
        have hp' : p r' = false := by
          cases hq : p r' with
          | false => rfl
          | true =>
            exact absurd (mem_ids.2 ⟨r', List.mem_filter.2 ⟨hr's, hq⟩, hid⟩) hnd
        have hr't : r' ∈ tgt := by
          refine Classical.byContradiction fun hn => ?_
          have := hcov r' hr's hn
          rw [hp'] at this
          exact Bool.false_ne_true this
        have : r' = r := eq_of_id tgt ht hr't hrt hid
        exact this ▸ hr's
      · exact hrs
    · intro hrs
      cases hq : p r with
      | true => exact Or.inr ⟨hrs, rfl⟩
      | false =>
        left
        have hrt : r ∈ tgt := by
          refine Classical.byContradiction fun hn => ?_
          have := hcov r hrs hn
          rw [hq] at this
          exact Bool.false_ne_true this
        refine ⟨hrt, fun hd => ?_⟩
        obtain ⟨r'', hr''d, hid⟩ := mem_ids.1 hd
        have hr''s := (List.mem_filter.1 hr''d).1
        have hp'' := (List.mem_filter.1 hr''d).2
        have : r'' = r := eq_of_id src hs hr''s hrs hid
        rw [this, hq] at hp''
        exact Bool.false_ne_true hp''

/-- Change detection (compare every source row with the target) always meets the
batch condition, so it is always correct. Its cost: it reads the whole source and
the whole target on every run. -/
theorem changeDetection_correct (tgt src : Table)
    (hs : (ids src).Nodup) (ht : (ids tgt).Nodup)
    (hsub : ∀ r ∈ tgt, r.id ∈ ids src) :
    ∀ r, r ∈ runWith (fun r => !decide (r ∈ tgt)) tgt src ↔ r ∈ src :=
  (run_correct_iff _ tgt src hs ht hsub).2 (by
    intro r _ hn; simp [hn])

/-! ## Revenue -/

def revenue (s : Table) : Nat := (s.map Row.amt).foldr (· + ·) 0

theorem nodup_of_ids {s : Table} (h : (ids s).Nodup) : s.Nodup := by
  have h' : List.Pairwise (· ≠ ·) (s.map Row.id) := h
  exact (List.pairwise_map.1 h').imp (fun hne e => hne (congrArg Row.id e))

theorem ids_nodup_run (p : Row → Bool) (tgt src : Table)
    (hs : (ids src).Nodup) (ht : (ids tgt).Nodup) :
    (ids (runWith p tgt src)).Nodup := by
  have ht' : List.Pairwise (fun a b : Row => a.id ≠ b.id) tgt :=
    List.pairwise_map.1 (show List.Pairwise (· ≠ ·) (tgt.map Row.id) from ht)
  have hs' : List.Pairwise (fun a b : Row => a.id ≠ b.id) src :=
    List.pairwise_map.1 (show List.Pairwise (· ≠ ·) (src.map Row.id) from hs)
  show List.Pairwise (· ≠ ·) ((runWith p tgt src).map Row.id)
  rw [List.pairwise_map]
  simp only [runWith, upsert]
  rw [List.pairwise_append]
  refine ⟨ht'.filter _, hs'.filter _, ?_⟩
  intro a ha b hb e
  have hna := (List.mem_filter.1 ha).2
  simp only [Bool.not_eq_true', decide_eq_false_iff_not] at hna
  exact hna (mem_ids.2 ⟨b, hb, e.symm⟩)

theorem foldr_add_perm {l₁ l₂ : List Nat} (h : l₁.Perm l₂) :
    l₁.foldr (· + ·) 0 = l₂.foldr (· + ·) 0 := by
  induction h with
  | nil => rfl
  | cons x _ ih => simp only [List.foldr, ih]
  | swap x y l => simp only [List.foldr]; omega
  | trans _ _ ih₁ ih₂ => exact ih₁.trans ih₂

/-- Under the batch condition, revenue on the incremental table equals revenue
on a full refresh. -/
theorem revenue_correct (p : Row → Bool) (tgt src : Table)
    (hs : (ids src).Nodup) (ht : (ids tgt).Nodup)
    (hsub : ∀ r ∈ tgt, r.id ∈ ids src) (hcov : Covered p tgt src) :
    revenue (runWith p tgt src) = revenue src := by
  have hmem := (run_correct_iff p tgt src hs ht hsub).2 hcov
  have hperm : (runWith p tgt src).Perm src :=
    (List.perm_ext_iff_of_nodup (nodup_of_ids (ids_nodup_run p tgt src hs ht))
      (nodup_of_ids hs)).2 hmem
  exact foldr_add_perm (hperm.map Row.amt)

/-! ## The defects, as concrete counterexamples (checked by evaluation) -/

/-- F1: an order placed before the watermark but loaded later is dropped.
Times are minutes; amounts are cents. -/
def f1_tgt : Table := [⟨1, 1000, 5000⟩]
def f1_src : Table := [⟨1, 1000, 5000⟩, ⟨2, 990, 2226⟩]
theorem f1_dropped : incRun 0 f1_tgt f1_src = [⟨1, 1000, 5000⟩] := by decide
theorem f1_revenue_short : revenue f1_src - revenue (incRun 0 f1_tgt f1_src) = 2226 := by decide

/-- F7: a correction to an order already loaded is ignored. -/
def f7_tgt : Table := [⟨1, 1000, 5000⟩, ⟨2, 990, 300⟩]
def f7_src : Table := [⟨1, 1000, 5000⟩, ⟨2, 990, 1572⟩]
theorem f7_ignored : ⟨2, 990, 300⟩ ∈ incRun 0 f7_tgt f7_src ∧
    ⟨2, 990, 1572⟩ ∉ incRun 0 f7_tgt f7_src := by decide
theorem f7_revenue_short : revenue f7_src - revenue (incRun 0 f7_tgt f7_src) = 1272 := by decide

/-- F5: a 3-day lookback catches a 2-day-late order but not an 11-day-late one.
Times are days. -/
def f5_tgt : Table := [⟨1, 100, 5000⟩]
def f5_src : Table := [⟨1, 100, 5000⟩, ⟨2, 98, 1166⟩, ⟨3, 89, 2226⟩]
theorem f5_lookback : incRun 3 f5_tgt f5_src = [⟨1, 100, 5000⟩, ⟨2, 98, 1166⟩] := by decide

/-- F8: if the first run sees an empty source, the target stays empty forever:
the watermark is NULL and the filter selects nothing, at any lookback. -/
theorem f8_stuck (L : Nat) (src : Table) : incRun L [] src = [] := by
  simp [incRun, runWith, upsert, maxT, passes]

end GreatBay
