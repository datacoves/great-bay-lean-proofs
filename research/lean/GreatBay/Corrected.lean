import GreatBay.Joins

/-!
# The corrected `orders` model (Phase 9, Experiment 11)

`Joins.lean` proves when the original `orders.sql` is wrong. This file proves a corrected
model right. Three changes, one per defect:

* **As-of joins (decision D9).** An order shows the price, supply cost and store name in
  effect when it was placed. The dimensions are a history `h : Nat → Dims` (in dbt:
  snapshots with the timestamp strategy), and an order joins to `h o.t`.
* **Select by load stamp, including the items' stamps.** Orders and order items carry
  `loaded_at`. A row's stamp is the newest of its order's and its items' stamps. A run
  reprocesses every order whose stamp is at or after the target's newest stamp, so a late
  item brings its order back (F19), as does a late or corrected order (F1, F7).
* **An empty target is a full refresh** (F8): with no watermark every order is selected.

Main results:
* `corrected_step`: under the assumptions in `Load`, if the target equals a full refresh of
  the previous load, one incremental run equals a full refresh of the new load.
* `first_run`: on an empty target, a run *is* a full refresh.
* `corrected_always`: from an empty table, after any sequence of loads that meet the
  assumptions, the table equals a full refresh of the latest load.

The assumptions (`Load`), each with the dbt test that checks it at run time:
1. Load stamps move forward: every new or changed order, and every new item, is stamped at
   or after every stamp already loaded.
2. Order items are only appended: never changed or removed in place.
3. Orders are never deleted (F13).
4. The dimension history is never rewritten for a time an already-loaded order was placed
   at: changes are not backdated, and no order is dated in the future (G4).
5. One row per order, in the source and in the target (F14; the `unique` tests).

Supplies work like products and are not modelled separately.
-/

namespace GreatBay
namespace Corrected

structure Order where
  id  : Nat
  t   : Nat   -- ordered_at
  amt : Nat   -- order_total, cents
  loc : Nat   -- location_id
  la  : Nat   -- loaded_at
deriving DecidableEq, Repr

structure Item where
  order : Nat   -- order_id
  sku   : Nat   -- product_id
  la    : Nat   -- loaded_at
deriving DecidableEq, Repr

/-- The dimensions as they were at each time (dbt snapshots). -/
abbrev History := Nat → Dims

structure Out where
  id       : Nat
  t        : Nat
  amt      : Nat
  items    : Nat
  subtotal : Option Nat
  name     : Nat
  la       : Nat   -- newest loaded_at of the order and its items
deriving DecidableEq, Repr

def mine (its : List Item) (o : Order) : List Item := its.filter (fun i => i.order == o.id)

def stampOf (o : Order) (m : List Item) : Nat := (m.map Item.la).foldr max o.la

/-- The as-of join: the dimensions in effect at `ordered_at`. -/
def enrich (its : List Item) (h : History) (o : Order) : Out :=
  let m := mine its o
  let d := h o.t
  { id := o.id, t := o.t, amt := o.amt, items := m.length,
    subtotal := if m.isEmpty then none
                else some ((m.map (fun i => d.price i.sku)).foldr (· + ·) 0),
    name := d.name o.loc, la := stampOf o m }

/-- The corrected model on a full refresh. -/
def build (os : List Order) (its : List Item) (h : History) : List Out :=
  os.map (enrich its h)

def maxLa : List Out → Option Nat
  | [] => none
  | r :: rs =>
    match maxLa rs with
    | none => some r.la
    | some m => some (max r.la m)

/-- At or after the watermark; with no watermark (empty target), always. -/
def atOrAfter (w : Option Nat) (x : Nat) : Bool :=
  match w with
  | none => true
  | some m => decide (m ≤ x)

/-- Which orders a run reprocesses: the order or one of its items is stamped at or after
the watermark. -/
def selected (w : Option Nat) (its : List Item) (o : Order) : Bool :=
  atOrAfter w o.la || (mine its o).any (fun i => atOrAfter w i.la)

/-- One incremental run of the corrected model: select, join as of `ordered_at`, then
delete+insert on `order_id`. -/
def incRun (tgt : List Out) (os : List Order) (its : List Item) (h : History) : List Out :=
  upsertG Out.id tgt (build (os.filter (selected (maxLa tgt) its)) its h)

/-! ## Lemmas -/

theorem le_foldr_max (m a : Nat) (xs : List Nat) :
    m ≤ xs.foldr max a ↔ m ≤ a ∨ ∃ x ∈ xs, m ≤ x := by
  induction xs with
  | nil => simp
  | cons x xs ih =>
    simp only [List.foldr_cons, List.mem_cons, exists_eq_or_imp]
    constructor
    · intro hm
      by_cases hx : m ≤ x
      · exact Or.inr (Or.inl hx)
      · have : m ≤ xs.foldr max a := by omega
        rcases ih.1 this with h | h
        · exact Or.inl h
        · exact Or.inr (Or.inr h)
    · rintro (h | h | h)
      · have := ih.2 (Or.inl h); omega
      · omega
      · have := ih.2 (Or.inr h); omega

theorem foldr_max_le (b a : Nat) (xs : List Nat) (ha : a ≤ b) (hx : ∀ x ∈ xs, x ≤ b) :
    xs.foldr max a ≤ b := by
  induction xs with
  | nil => simpa using ha
  | cons x xs ih =>
    simp only [List.foldr_cons]
    have h1 := hx x (List.mem_cons_self _ _)
    have h2 := ih (fun y hy => hx y (List.mem_cons_of_mem _ hy))
    omega

/-- The stamp of the joined row is at or after the watermark exactly when the order or one
of its items is. -/
theorem atOrAfter_stamp (w : Option Nat) (o : Order) (m : List Item) :
    atOrAfter w (stampOf o m) = (atOrAfter w o.la || m.any (fun i => atOrAfter w i.la)) := by
  cases w with
  | none => simp [atOrAfter]
  | some b =>
    simp only [atOrAfter, stampOf]
    apply Bool.eq_iff_iff.2
    simp only [decide_eq_true_eq, Bool.or_eq_true, List.any_eq_true]
    rw [le_foldr_max]
    simp only [List.mem_map]
    constructor
    · rintro (h | ⟨x, ⟨a, ha, rfl⟩, hx⟩)
      · exact Or.inl h
      · exact Or.inr ⟨a, ha, hx⟩
    · rintro (h | ⟨a, ha, hx⟩)
      · exact Or.inl h
      · exact Or.inr ⟨_, ⟨a, ha, rfl⟩, hx⟩

theorem selected_eq (w : Option Nat) (its : List Item) (h : History) (o : Order) :
    selected w its o = atOrAfter w (enrich its h o).la := by
  simp only [selected, enrich, atOrAfter_stamp]

theorem build_filter (w : Option Nat) (os : List Order) (its : List Item) (h : History) :
    build (os.filter (selected w its)) its h =
      (build os its h).filter (fun r => atOrAfter w r.la) := by
  induction os with
  | nil => rfl
  | cons o os ih =>
    simp only [build] at ih ⊢
    rw [List.filter_cons, List.map_cons, List.filter_cons, selected_eq w its h o]
    split <;> simp [ih]

theorem incRun_eq (tgt : List Out) (os : List Order) (its : List Item) (h : History) :
    incRun tgt os its h =
      runWithG Out.id (fun r => atOrAfter (maxLa tgt) r.la) tgt (build os its h) := by
  simp only [incRun, runWithG, build_filter]

theorem maxLa_le (tgt : List Out) (b : Nat) (hb : ∀ r ∈ tgt, r.la ≤ b) :
    atOrAfter (maxLa tgt) b = true := by
  induction tgt with
  | nil => rfl
  | cons r rs ih =>
    have h1 := hb r (List.mem_cons_self _ _)
    have h2 := ih (fun x hx => hb x (List.mem_cons_of_mem _ hx))
    simp only [maxLa]
    split
    · simp [atOrAfter, h1]
    · next m hm =>
      rw [hm] at h2
      simp only [atOrAfter, decide_eq_true_eq] at h2 ⊢
      omega

theorem atOrAfter_mono (w : Option Nat) (x y : Nat) (hx : atOrAfter w x = true) (hxy : x ≤ y) :
    atOrAfter w y = true := by
  cases w with
  | none => rfl
  | some m => simp only [atOrAfter, decide_eq_true_eq] at hx ⊢; omega

/-! ## The assumptions -/

/-- Every stamp already loaded. -/
def stamps (os : List Order) (its : List Item) : List Nat := os.map Order.la ++ its.map Item.la

/-- One load, from the source as of the previous run (`os0`, `its0`, `h0`) to the source
as of this run (`os1`, `its1`, `h1`). -/
structure Load (os0 : List Order) (its0 : List Item) (h0 : History)
    (os1 : List Order) (its1 : List Item) (h1 : History) : Prop where
  /-- Assumption 1, orders: a new or changed order is stamped at or after every loaded stamp. -/
  fwdOrders : ∀ o ∈ os1, o ∉ os0 → ∀ x ∈ stamps os0 its0, x ≤ o.la
  /-- Assumption 2 (items only appended) and assumption 1 for the new items. -/
  appended : ∃ new, its1 = its0 ++ new ∧ ∀ i ∈ new, ∀ x ∈ stamps os0 its0, x ≤ i.la
  /-- Assumption 3: no order is deleted. -/
  noDelete : ∀ o ∈ os0, ∃ o' ∈ os1, o'.id = o.id
  /-- Assumption 4: history is not rewritten for a time an already-loaded order was placed. -/
  asOf : ∀ o ∈ os0, h1 o.t = h0 o.t

theorem target_le (tgt : List Out) (os0 : List Order) (its0 : List Item) (h0 : History)
    (htgt : ∀ r, r ∈ tgt ↔ r ∈ build os0 its0 h0) (b : Nat)
    (hb : ∀ x ∈ stamps os0 its0, x ≤ b) : atOrAfter (maxLa tgt) b = true := by
  apply maxLa_le
  intro r hr
  obtain ⟨o, ho, rfl⟩ := List.mem_map.1 ((htgt r).1 hr)
  apply foldr_max_le
  · exact hb _ (List.mem_append_left _ (List.mem_map_of_mem _ ho))
  · intro x hx
    obtain ⟨i, hi, rfl⟩ := List.mem_map.1 hx
    exact hb _ (List.mem_append_right _ (List.mem_map_of_mem _ (List.mem_filter.1 hi).1))

/-! ## The main theorems -/

/-- **One run is correct.** If the target equals a full refresh of the previous load, and
the load meets the assumptions, one incremental run of the corrected model equals a full
refresh of the new load. -/
theorem corrected_step (tgt : List Out) (os0 : List Order) (its0 : List Item) (h0 : History)
    (os1 : List Order) (its1 : List Item) (h1 : History)
    (hL : Load os0 its0 h0 os1 its1 h1)
    (htgt : ∀ r, r ∈ tgt ↔ r ∈ build os0 its0 h0)
    (ht : (keys Out.id tgt).Nodup) (hs : (keys Out.id (build os1 its1 h1)).Nodup) :
    ∀ r, r ∈ incRun tgt os1 its1 h1 ↔ r ∈ build os1 its1 h1 := by
  rw [incRun_eq]
  have hsub : ∀ r ∈ tgt, Out.id r ∈ keys Out.id (build os1 its1 h1) := by
    intro r hr
    obtain ⟨o, ho, rfl⟩ := List.mem_map.1 ((htgt r).1 hr)
    obtain ⟨o', ho', hid⟩ := hL.noDelete o ho
    exact (mem_keys Out.id).2 ⟨enrich its1 h1 o', List.mem_map_of_mem _ ho', hid⟩
  apply (run_correct_iffG Out.id _ tgt _ hs ht hsub).2
  intro r hr hnt
  obtain ⟨o, ho, rfl⟩ := List.mem_map.1 hr
  simp only [enrich, atOrAfter_stamp, Bool.or_eq_true, List.any_eq_true]
  by_cases hold : o ∈ os0
  · obtain ⟨new, hits, hnew⟩ := hL.appended
    by_cases hn : mine new o = []
    · exfalso
      apply hnt
      have heq : enrich its1 h1 o = enrich its0 h0 o := by
        simp only [enrich, mine, hits, List.filter_append] at hn ⊢
        rw [hn, List.append_nil, hL.asOf o hold]
      rw [heq]
      exact (htgt _).2 (List.mem_map_of_mem _ hold)
    · obtain ⟨i, hi⟩ := List.exists_mem_of_ne_nil _ hn
      have hi' := List.mem_filter.1 hi
      right
      refine ⟨i, ?_, target_le tgt os0 its0 h0 htgt _ (hnew i hi'.1)⟩
      simp only [mine, hits, List.filter_append]
      exact List.mem_append_right _ hi
  · left
    exact target_le tgt os0 its0 h0 htgt _ (hL.fwdOrders o ho hold)

/-- **The first run.** On an empty target there is no watermark, every order is selected,
and the run is exactly a full refresh (the fix for F8). -/
theorem first_run (os : List Order) (its : List Item) (h : History) :
    incRun [] os its h = build os its h := by
  have : os.filter (selected none its) = os :=
    List.filter_eq_self.2 (fun o _ => by simp [selected, atOrAfter])
  simp [incRun, upsertG, keys, maxLa, this]

theorem incRun_nodup (tgt : List Out) (os : List Order) (its : List Item) (h : History)
    (ht : (keys Out.id tgt).Nodup) (hs : (keys Out.id (build os its h)).Nodup) :
    (keys Out.id (incRun tgt os its h)).Nodup := by
  rw [incRun_eq]
  simp only [runWithG, upsertG, keys, List.map_append]
  have hd : (List.map Out.id ((build os its h).filter (fun r => atOrAfter (maxLa tgt) r.la))).Nodup :=
    List.Nodup.sublist ((List.filter_sublist _).map _) hs
  have hf : (List.map Out.id (tgt.filter (fun r =>
      !decide (Out.id r ∈ keys Out.id ((build os its h).filter
        (fun r => atOrAfter (maxLa tgt) r.la)))))).Nodup :=
    List.Nodup.sublist ((List.filter_sublist _).map _) ht
  unfold List.Nodup at hd hf ⊢
  rw [List.pairwise_append]
  refine ⟨hf, hd, ?_⟩
  intro a ha b hb hab
  obtain ⟨x, hx, rfl⟩ := List.mem_map.1 ha
  have hx' := (List.mem_filter.1 hx).2
  simp only [Bool.not_eq_true', decide_eq_false_iff_not] at hx'
  exact hx' (hab ▸ hb)

/-! ## Every run, from an empty table -/

structure State where
  os  : List Order
  its : List Item
  h   : History

def buildS (s : State) : List Out := build s.os s.its s.h

def LoadS (s0 s1 : State) : Prop := Load s0.os s0.its s0.h s1.os s1.its s1.h

def runAll (tgt : List Out) : List State → List Out
  | [] => tgt
  | s :: ss => runAll (incRun tgt s.os s.its s.h) ss

theorem runAll_correct : ∀ (ss : List State) (tgt : List Out) (s : State),
    (∀ r, r ∈ tgt ↔ r ∈ buildS s) → (keys Out.id tgt).Nodup →
    (∀ x ∈ ss, (keys Out.id (buildS x)).Nodup) → List.Chain LoadS s ss →
    ∀ r, r ∈ runAll tgt ss ↔ r ∈ buildS (ss.getLastD s)
  | [], tgt, s, htgt, _, _, _ => by simpa [runAll] using htgt
  | x :: xs, tgt, s, htgt, ht, hn, hc => by
    have hc' := List.chain_cons.1 hc
    have hx := hn x (List.mem_cons_self _ _)
    have step := corrected_step tgt s.os s.its s.h x.os x.its x.h hc'.1 htgt ht hx
    have nd := incRun_nodup tgt x.os x.its x.h ht hx
    simp only [runAll, List.getLastD_cons]
    exact runAll_correct xs _ x step nd (fun y hy => hn y (List.mem_cons_of_mem _ hy)) hc'.2

/-- **The corrected model is always right.** Start from an empty table. After any sequence
of loads in which each load meets the assumptions (`Load`) and each source has one row per
order, the table holds exactly a full refresh of the latest load. -/
theorem corrected_always (s : State) (ss : List State)
    (hn : ∀ x ∈ s :: ss, (keys Out.id (buildS x)).Nodup) (hc : List.Chain LoadS s ss) :
    ∀ r, r ∈ runAll [] (s :: ss) ↔ r ∈ buildS (ss.getLastD s) := by
  simp only [runAll, first_run]
  exact runAll_correct ss (buildS s) s (fun _ => Iff.rfl)
    (hn s (List.mem_cons_self _ _)) (fun y hy => hn y (List.mem_cons_of_mem _ hy)) hc

/-! ## The defects of Experiment 10, now fixed (checked by evaluation)

Same data as `Joins.lean`. Times are minutes; load stamps are the load number. Load 1
brings `oA` (without its items) and `oB`; load 2 brings `oD`, which moves the watermark
past both; load 3 brings `oC` and, for the late-items case, `oA`'s items. -/

def h0 : History := fun _ => d0

def oA : Order := ⟨1, 990, 1802, 1, 1⟩
def oB : Order := ⟨2, 1000, 1802, 1, 1⟩
def oD : Order := ⟨4, 1005, 1802, 1, 2⟩
def oC : Order := ⟨3, 1010, 1802, 1, 3⟩
def itemsOf (o la : Nat) : List Item := [⟨o, 2, la⟩, ⟨o, 5, la⟩]

/-- The same rows, as sets. -/
def sameRows (a b : List Out) : Bool := a.all (· ∈ b) && b.all (· ∈ a)

/-- Late items: `oA`'s items arrive in load 3, after the watermark has passed `oA`. The
corrected run picks them up (the original, `late_items_missed`, did not). `oB` is not
reprocessed; `oD` is, because it holds the watermark and the filter is `>=` (harmless). -/
def lateIts0 : List Item := itemsOf 2 1 ++ itemsOf 4 2
def lateTgt : List Out := build [oA, oB, oD] lateIts0 h0
def lateIts1 : List Item := lateIts0 ++ itemsOf 1 3 ++ itemsOf 3 3
theorem late_items_fixed :
    sameRows (incRun lateTgt [oA, oB, oD, oC] lateIts1 h0) (build [oA, oB, oD, oC] lateIts1 h0)
      = true ∧
    (incRun lateTgt [oA, oB, oD, oC] lateIts1 h0).find? (·.id = 1)
      = some ⟨1, 990, 1802, 2, some 1600, 10, 3⟩ ∧
    ([oA, oB, oD].filter (selected (maxLa lateTgt) lateIts1)).map Order.id = [1, 4] := by
  decide

/-- Price rise and rename, effective from 1007 (after `oD`, before `oC`). Old orders keep
the old price and name on both paths (D9); the new order gets the new ones. -/
def hChange : History := fun t => if t < 1007 then d0 else
  { price := dPrice.price, name := dRename.name }
def chgIts0 : List Item := itemsOf 1 1 ++ itemsOf 2 1 ++ itemsOf 4 2
def chgTgt : List Out := build [oA, oB, oD] chgIts0 h0
def chgIts1 : List Item := chgIts0 ++ itemsOf 3 3
theorem change_as_of :
    sameRows (incRun chgTgt [oA, oB, oD, oC] chgIts1 hChange)
      (build [oA, oB, oD, oC] chgIts1 hChange) = true ∧
    (build [oA, oB, oD, oC] chgIts1 hChange).map (fun r => (r.id, r.subtotal, r.name)) =
      [(1, some 1600, 10), (2, some 1600, 10), (4, some 1600, 10), (3, some 1700, 11)] := by
  decide

/-- A backdated price rise (assumption 4 broken): effective from 995, so it should apply to
`oB` (placed at 1000), which was already loaded. The full refresh restates `oB`; the
incremental run does not, and the two tables differ. -/
def hBack : History := fun t => if t < 995 then d0 else { price := dPrice.price, name := d0.name }
theorem backdated_breaks :
    ((incRun chgTgt [oA, oB, oD, oC] chgIts1 hBack).find? (·.id = 2)).map Out.subtotal
      = some (some 1600) ∧
    ((build [oA, oB, oD, oC] chgIts1 hBack).find? (·.id = 2)).map Out.subtotal
      = some (some 1700) := by decide

end Corrected
end GreatBay
