import GreatBay.Corrected

/-!
# Corrected.Order items with versions and status (Phase 10c)

`Corrected.lean` assumes order items are only ever appended (assumption 2). The independent review
(`REVIEW.md`) says that is false: individual items are refunded or returned while the order
stays valid, and items get edited.

This file replaces "items are only appended" with a weaker, checkable rule:

* An item is **changed in place** (refunded, returned, re-priced to another product) by a new
  version of the same item, on the same order, stamped at or after every stamp already loaded.
* An item is **never hard-deleted**: a removal arrives as a status (`active := false`), like a
  delete marker for orders (D11).
* New items are stamped forward, as before.

The order row counts and prices only **active** items, but its load stamp is the newest stamp
of *all* its items, so a refund reselects the order.

Main results:
* `items_step`: one run of the model equals a full refresh, under the new rule.
* `items_first_run`, `items_always`: from an empty table, after any sequence of such loads.
* `refund_drops_item`, `edit_unstamped_missed`: a refund on an example, and the negative case
  (an edit that keeps its old stamp is never picked up).
-/

namespace GreatBay
namespace Items

open Corrected (History atOrAfter maxLa le_foldr_max foldr_max_le maxLa_le)

structure Item where
  id     : Nat
  order  : Nat   -- order_id
  sku    : Nat   -- product_id
  active : Bool  -- false once refunded, returned or removed
  la     : Nat   -- loaded_at of this version
deriving DecidableEq, Repr

def mine (its : List Item) (o : Corrected.Order) : List Item := its.filter (fun i => i.order == o.id)

def live (m : List Item) : List Item := m.filter Item.active

/-- The order's stamp: newest of the order and **all** its items, active or not. -/
def stampOf (o : Corrected.Order) (m : List Item) : Nat := (m.map Item.la).foldr max o.la

/-- As-of join, counting and pricing only active items. -/
def enrich (its : List Item) (h : History) (o : Corrected.Order) : Corrected.Out :=
  let m := mine its o
  let a := live m
  let d := h o.t
  { id := o.id, t := o.t, amt := o.amt, items := a.length,
    subtotal := if a.isEmpty then none
                else some ((a.map (fun i => d.price i.sku)).foldr (· + ·) 0),
    name := d.name o.loc, la := stampOf o m }

def build (os : List Corrected.Order) (its : List Item) (h : History) : List Corrected.Out :=
  os.map (enrich its h)

def selected (w : Option Nat) (its : List Item) (o : Corrected.Order) : Bool :=
  atOrAfter w o.la || (mine its o).any (fun i => atOrAfter w i.la)

def incRun (tgt : List Corrected.Out) (os : List Corrected.Order) (its : List Item) (h : History) : List Corrected.Out :=
  upsertG Corrected.Out.id tgt (build (os.filter (selected (maxLa tgt) its)) its h)

/-! ## Selection reads the row's stamp -/

theorem atOrAfter_stamp (w : Option Nat) (o : Corrected.Order) (m : List Item) :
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

theorem selected_eq (w : Option Nat) (its : List Item) (h : History) (o : Corrected.Order) :
    selected w its o = atOrAfter w (enrich its h o).la := by
  simp only [selected, enrich, atOrAfter_stamp]

theorem build_filter (w : Option Nat) (os : List Corrected.Order) (its : List Item) (h : History) :
    build (os.filter (selected w its)) its h =
      (build os its h).filter (fun r => atOrAfter w r.la) := by
  induction os with
  | nil => rfl
  | cons o os ih =>
    simp only [build] at ih ⊢
    rw [List.filter_cons, List.map_cons, List.filter_cons, selected_eq w its h o]
    split <;> simp [ih]

theorem incRun_eq (tgt : List Corrected.Out) (os : List Corrected.Order) (its : List Item) (h : History) :
    incRun tgt os its h =
      runWithG Corrected.Out.id (fun r => atOrAfter (maxLa tgt) r.la) tgt (build os its h) := by
  simp only [incRun, runWithG, build_filter]

/-! ## The rule for items -/

def stamps (os : List Corrected.Order) (its : List Item) : List Nat := os.map Corrected.Order.la ++ its.map Item.la

/-- One load. `upd` gives each loaded item's version in the new source: itself, or a new
version on the same order stamped forward. -/
structure Load (os0 : List Corrected.Order) (its0 : List Item) (h0 : History)
    (os1 : List Corrected.Order) (its1 : List Item) (h1 : History) : Prop where
  fwdOrders : ∀ o ∈ os1, o ∉ os0 → ∀ x ∈ stamps os0 its0, x ≤ o.la
  /-- Items are changed in place by restamped versions on the same order, never deleted;
  new items are stamped forward. Replaces "items are only appended". -/
  versioned : ∃ (upd : Item → Item) (new : List Item), its1 = its0.map upd ++ new ∧
    (∀ i ∈ its0, upd i = i ∨ ((upd i).order = i.order ∧ ∀ x ∈ stamps os0 its0, x ≤ (upd i).la)) ∧
    (∀ i ∈ new, ∀ x ∈ stamps os0 its0, x ≤ i.la)
  noDelete : ∀ o ∈ os0, ∃ o' ∈ os1, o'.id = o.id
  asOf : ∀ o ∈ os0, h1 o.t = h0 o.t

theorem filter_map_order (upd : Item → Item) (o : Corrected.Order) :
    ∀ (l : List Item), (∀ i ∈ l, (upd i).order = i.order) →
      (l.map upd).filter (fun i => i.order == o.id) = (l.filter (fun i => i.order == o.id)).map upd
  | [], _ => rfl
  | i :: l, h => by
    have hi := h i (List.mem_cons_self _ _)
    have ih := filter_map_order upd o l (fun j hj => h j (List.mem_cons_of_mem _ hj))
    simp only [List.map_cons, List.filter_cons, hi]
    split <;> simp [ih]

theorem map_eq_self (f : Item → Item) : ∀ (l : List Item), (∀ i ∈ l, f i = i) → l.map f = l
  | [], _ => rfl
  | i :: l, h => by
    simp only [List.map_cons, h i (List.mem_cons_self _ _),
      map_eq_self f l (fun j hj => h j (List.mem_cons_of_mem _ hj))]

theorem target_le (tgt : List Corrected.Out) (os0 : List Corrected.Order) (its0 : List Item) (h0 : History)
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

/-- **One run is correct** with items refunded, returned or edited in place. -/
theorem items_step (tgt : List Corrected.Out) (os0 : List Corrected.Order) (its0 : List Item) (h0 : History)
    (os1 : List Corrected.Order) (its1 : List Item) (h1 : History)
    (hL : Load os0 its0 h0 os1 its1 h1)
    (htgt : ∀ r, r ∈ tgt ↔ r ∈ build os0 its0 h0)
    (ht : (keys Corrected.Out.id tgt).Nodup) (hs : (keys Corrected.Out.id (build os1 its1 h1)).Nodup) :
    ∀ r, r ∈ incRun tgt os1 its1 h1 ↔ r ∈ build os1 its1 h1 := by
  rw [incRun_eq]
  have hsub : ∀ r ∈ tgt, Corrected.Out.id r ∈ keys Corrected.Out.id (build os1 its1 h1) := by
    intro r hr
    obtain ⟨o, ho, rfl⟩ := List.mem_map.1 ((htgt r).1 hr)
    obtain ⟨o', ho', hid⟩ := hL.noDelete o ho
    exact (mem_keys Corrected.Out.id).2 ⟨enrich its1 h1 o', List.mem_map_of_mem _ ho', hid⟩
  apply (run_correct_iffG Corrected.Out.id _ tgt _ hs ht hsub).2
  intro r hr hnt
  obtain ⟨o, ho, rfl⟩ := List.mem_map.1 hr
  simp only [enrich, atOrAfter_stamp, Bool.or_eq_true, List.any_eq_true]
  by_cases hold : o ∈ os0
  · obtain ⟨upd, new, hits, hupd, hnew⟩ := hL.versioned
    have hord : ∀ i ∈ its0, (upd i).order = i.order := by
      intro i hi
      rcases hupd i hi with h | h
      · rw [h]
      · exact h.1
    have hm : mine its1 o = (mine its0 o).map upd ++ mine new o := by
      simp only [mine, hits, List.filter_append, filter_map_order upd o its0 hord]
    by_cases hch : ∃ i ∈ mine its0 o, upd i ≠ i
    · obtain ⟨i, hi, hne⟩ := hch
      have hi0 := (List.mem_filter.1 hi).1
      have hfwd : ∀ x ∈ stamps os0 its0, x ≤ (upd i).la := by
        rcases hupd i hi0 with h | h
        · exact absurd h hne
        · exact h.2
      right
      refine ⟨upd i, ?_, target_le tgt os0 its0 h0 htgt _ hfwd⟩
      rw [hm]
      exact List.mem_append_left _ (List.mem_map_of_mem _ hi)
    · have hsame : ∀ i ∈ mine its0 o, upd i = i := by
        intro i hi
        by_contra hne
        exact hch ⟨i, hi, hne⟩
      by_cases hn : mine new o = []
      · exfalso
        apply hnt
        have hmine : mine its1 o = mine its0 o := by
          rw [hm, hn, List.append_nil, map_eq_self upd _ hsame]
        have heq : enrich its1 h1 o = enrich its0 h0 o := by
          simp only [enrich, hmine, hL.asOf o hold]
        rw [heq]
        exact (htgt _).2 (List.mem_map_of_mem _ hold)
      · obtain ⟨i, hi⟩ := List.exists_mem_of_ne_nil _ hn
        have hi' := List.mem_filter.1 hi
        right
        refine ⟨i, ?_, target_le tgt os0 its0 h0 htgt _ (hnew i hi'.1)⟩
        rw [hm]
        exact List.mem_append_right _ hi
  · left
    exact target_le tgt os0 its0 h0 htgt _ (hL.fwdOrders o ho hold)

theorem items_first_run (os : List Corrected.Order) (its : List Item) (h : History) :
    incRun [] os its h = build os its h := by
  have : os.filter (selected none its) = os :=
    List.filter_eq_self.2 (fun o _ => by simp [selected, atOrAfter])
  simp only [incRun, maxLa, this]
  have hk : keys Corrected.Out.id ([] : List Corrected.Out) = [] := rfl
  simp [upsertG]

theorem incRun_nodup (tgt : List Corrected.Out) (os : List Corrected.Order) (its : List Item) (h : History)
    (ht : (keys Corrected.Out.id tgt).Nodup) (hs : (keys Corrected.Out.id (build os its h)).Nodup) :
    (keys Corrected.Out.id (incRun tgt os its h)).Nodup := by
  rw [incRun_eq]
  have hd : (List.map Corrected.Out.id ((build os its h).filter (fun r => atOrAfter (maxLa tgt) r.la))).Nodup :=
    List.Nodup.sublist ((List.filter_sublist _).map _) hs
  have hf : (List.map Corrected.Out.id (tgt.filter (fun r =>
      !decide (Corrected.Out.id r ∈ keys Corrected.Out.id ((build os its h).filter
        (fun r => atOrAfter (maxLa tgt) r.la)))))).Nodup :=
    List.Nodup.sublist ((List.filter_sublist _).map _) ht
  simp only [runWithG, upsertG, keys, List.map_append]
  unfold List.Nodup at hd hf ⊢
  rw [List.pairwise_append]
  refine ⟨hf, hd, ?_⟩
  intro a ha b hb hab
  obtain ⟨x, hx, rfl⟩ := List.mem_map.1 ha
  have hx' := (List.mem_filter.1 hx).2
  rw [Bool.not_eq_true', decide_eq_false_iff_not] at hx'
  exact hx' (hab ▸ hb)

structure State where
  os  : List Corrected.Order
  its : List Item
  h   : History

def buildS (s : State) : List Corrected.Out := build s.os s.its s.h
def LoadS (s0 s1 : State) : Prop := Load s0.os s0.its s0.h s1.os s1.its s1.h

def runAll (tgt : List Corrected.Out) : List State → List Corrected.Out
  | [] => tgt
  | s :: ss => runAll (incRun tgt s.os s.its s.h) ss

theorem runAll_correct : ∀ (ss : List State) (tgt : List Corrected.Out) (s : State),
    (∀ r, r ∈ tgt ↔ r ∈ buildS s) → (keys Corrected.Out.id tgt).Nodup →
    (∀ x ∈ ss, (keys Corrected.Out.id (buildS x)).Nodup) → List.Chain LoadS s ss →
    ∀ r, r ∈ runAll tgt ss ↔ r ∈ buildS (ss.getLastD s)
  | [], tgt, s, htgt, _, _, _ => by simpa [runAll] using htgt
  | x :: xs, tgt, s, htgt, ht, hn, hc => by
    have hc' := List.chain_cons.1 hc
    have hx := hn x (List.mem_cons_self _ _)
    have step := items_step tgt s.os s.its s.h x.os x.its x.h hc'.1 htgt ht hx
    have nd := incRun_nodup tgt x.os x.its x.h ht hx
    simp only [runAll, List.getLastD_cons]
    exact runAll_correct xs _ x step nd (fun y hy => hn y (List.mem_cons_of_mem _ hy)) hc'.2

/-- **Always right, with refunds, returns and edits.** From an empty table, after any sequence
of loads that meet `Load`, the table holds exactly a full refresh of the latest load. -/
theorem items_always (s : State) (ss : List State)
    (hn : ∀ x ∈ s :: ss, (keys Corrected.Out.id (buildS x)).Nodup) (hc : List.Chain LoadS s ss) :
    ∀ r, r ∈ runAll [] (s :: ss) ↔ r ∈ buildS (ss.getLastD s) := by
  have h0 := hn s (List.mem_cons_self _ _)
  have hfirst : ∀ r, r ∈ incRun [] s.os s.its s.h ↔ r ∈ buildS s := by
    intro r; rw [items_first_run]; rfl
  have hnd : (keys Corrected.Out.id (incRun [] s.os s.its s.h)).Nodup := by
    rw [items_first_run]; exact h0
  exact runAll_correct ss _ s hfirst hnd (fun y hy => hn y (List.mem_cons_of_mem _ hy)) hc

/-! ## Examples (checked by evaluation)

Corrected.Order 1 at time 10 has two items: sku 1 (1100) and sku 2 (500). -/

def d : Dims := ⟨fun s => if s == 1 then 1100 else 500, fun _ => 0⟩
def o1 : Corrected.Order := ⟨1, 10, 1802, 0, 12⟩
def its0 : List Item := [⟨1, 1, 1, true, 12⟩, ⟨2, 1, 2, true, 12⟩]
/-- Item 1 refunded at 20: a new version, restamped. -/
def itsRefund : List Item := [⟨1, 1, 1, false, 20⟩, ⟨2, 1, 2, true, 12⟩]
/-- Item 1 edited to sku 2 but keeping its old stamp: breaks the rule. -/
def itsUnstamped : List Item := [⟨1, 1, 2, true, 12⟩, ⟨2, 1, 2, true, 12⟩]

/-- A refund reselects the order and drops the item from its count and subtotal. -/
theorem refund_drops_item :
    incRun (build [o1] its0 (fun _ => d)) [o1] itsRefund (fun _ => d) =
      build [o1] itsRefund (fun _ => d) ∧
    (enrich itsRefund (fun _ => d) o1).subtotal = some 500 := by decide

/-- An edit that keeps its old stamp is never picked up: the table keeps the old subtotal
while a full refresh shows the new one. -/
theorem edit_unstamped_missed :
    (incRun (build [⟨1, 10, 1802, 0, 12⟩, ⟨2, 11, 100, 0, 15⟩] its0 (fun _ => d))
        [⟨1, 10, 1802, 0, 12⟩, ⟨2, 11, 100, 0, 15⟩] itsUnstamped (fun _ => d)) ≠
      build [⟨1, 10, 1802, 0, 12⟩, ⟨2, 11, 100, 0, 15⟩] itsUnstamped (fun _ => d) := by decide

end Items
end GreatBay
