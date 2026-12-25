import GreatBay.Corrected
set_option linter.unnecessarySimpa false

/-!
# Dimension versions dated by first-seen time (Phase 10b, decision D10)

`Corrected.lean` proves the corrected `orders` model equals a full refresh under five
assumptions. Assumption 4 there (`Load.asOf`) says the dimension history is never rewritten
for a time an already-loaded order was placed at. The independent review (`REVIEW.md`) says backdated
price and name changes happen all the time, so as an assumption about the *source* it is
false.

D10 settles what "correct" means: a change takes effect from when it was entered; past
orders are never restated automatically, and any correction is a separate adjustment. This
file shows that, once the snapshots date each version by the time the loader first brought
it in (`loaded_at`), not by the source's `updated_at`, assumption 4 is no longer about the
source at all. It follows from two checks that run on every load:

* **No order is dated in the future:** `ordered_at ≤ loaded_at`
  (`assert_orders_not_future_dated`, already in Experiment 11).
* **Dimension versions are stamped after everything already loaded:** a new version's
  `loaded_at` is later than every order and item stamp already loaded
  (`assert_dims_loaded_at_forward`, Experiment 14).

A backdated source `updated_at` is never read, so backdating cannot reach an order that is
already loaded. The one way history can still move is rebuilding the snapshot from the
current source (`snapshot_rebuilt_restates`): the snapshot is a record, not a cache.

Main results:
* `hist_append_after`: appending versions stamped after `t` leaves the history at `t`
  unchanged.
* `asOf_of_firstSeen`: the two checks imply `Corrected.Load.asOf`.
* `firstSeen_always`: the corrected model equals a full refresh after any sequence of loads
  that meet assumptions 1–3 and 5 and the two checks, with backdating allowed in the source.
-/

namespace GreatBay
namespace FirstSeen

open Corrected

/-- One dimension version as the snapshot records it: the dimensions, dated by the load that
first brought them in. The source's own `updated_at` (possibly backdated) is not kept. -/
structure Ver where
  la : Nat    -- loaded_at of the change: when we first saw it
  d  : Dims

/-- The snapshot as an as-of history: at time `t`, the newest version first seen at or
before `t`; before any version, the baseline `d0`. -/
def hist (d0 : Dims) (vs : List Ver) (t : Nat) : Dims :=
  (vs.filter (fun v => decide (v.la ≤ t))).foldl (fun _ v => v.d) d0

/-- Appending versions first seen after `t` leaves the history at `t` unchanged. -/
theorem hist_append_after (d0 : Dims) (vs new : List Ver) (t : Nat)
    (hnew : ∀ v ∈ new, t < v.la) : hist d0 (vs ++ new) t = hist d0 vs t := by
  have hf : new.filter (fun v => decide (v.la ≤ t)) = [] := by
    rw [List.filter_eq_nil_iff]
    intro v hv
    have := hnew v hv
    simp only [decide_eq_true_eq]
    omega
  simp only [hist, List.filter_append, hf, List.append_nil]

/-- **Assumption 4 from two run-time checks.** If no already-loaded order is dated after its
own load stamp, and every new dimension version is stamped after every stamp already loaded,
then the history at every already-loaded order's time is unchanged. -/
theorem asOf_of_firstSeen (os0 : List Corrected.Order) (its0 : List Corrected.Item) (d0 : Dims)
    (vs new : List Ver)
    (hfut : ∀ o ∈ os0, o.t ≤ o.la)
    (hfwd : ∀ v ∈ new, ∀ x ∈ stamps os0 its0, x < v.la) :
    ∀ o ∈ os0, hist d0 (vs ++ new) o.t = hist d0 vs o.t := by
  intro o ho
  apply hist_append_after
  intro v hv
  have h1 := hfut o ho
  have h2 := hfwd v hv o.la (List.mem_append_left _ (List.mem_map_of_mem _ ho))
  omega

/-- One load under first-seen dating. The source may backdate as it likes: only the load
stamps are read. -/
structure LoadFS (os0 : List Corrected.Order) (its0 : List Corrected.Item) (vs0 : List Ver)
    (os1 : List Corrected.Order) (its1 : List Corrected.Item) (vs1 : List Ver) : Prop where
  /-- Assumption 1, orders (`assert_loaded_at_forward`). -/
  fwdOrders : ∀ o ∈ os1, o ∉ os0 → ∀ x ∈ stamps os0 its0, x ≤ o.la
  /-- Assumption 2 and assumption 1 for items (Phase 10c removes assumption 2). -/
  appended : ∃ new, its1 = its0 ++ new ∧ ∀ i ∈ new, ∀ x ∈ stamps os0 its0, x ≤ i.la
  /-- Assumption 3 (handled by delete markers and the settle-point check, D11). -/
  noDelete : ∀ o ∈ os0, ∃ o' ∈ os1, o'.id = o.id
  /-- The snapshot only appends: it is never rebuilt from the current source. -/
  snapAppend : ∃ new, vs1 = vs0 ++ new ∧ ∀ v ∈ new, ∀ x ∈ stamps os0 its0, x < v.la
  /-- No already-loaded order is dated in the future (`assert_orders_not_future_dated`). -/
  notFuture : ∀ o ∈ os0, o.t ≤ o.la

/-- A first-seen load is a `Corrected.Load`: assumption 4 is discharged. -/
theorem load_of_loadFS (d0 : Dims) (os0 : List Corrected.Order) (its0 : List Corrected.Item) (vs0 : List Ver)
    (os1 : List Corrected.Order) (its1 : List Corrected.Item) (vs1 : List Ver)
    (hL : LoadFS os0 its0 vs0 os1 its1 vs1) :
    Corrected.Load os0 its0 (hist d0 vs0) os1 its1 (hist d0 vs1) := by
  obtain ⟨new, hvs, hfwd⟩ := hL.snapAppend
  refine ⟨hL.fwdOrders, hL.appended, hL.noDelete, ?_⟩
  intro o ho
  subst hvs
  exact asOf_of_firstSeen os0 its0 d0 vs0 new hL.notFuture hfwd o ho

/-- The source as of one run, with the snapshot's version log. -/
structure StateFS where
  os  : List Corrected.Order
  its : List Corrected.Item
  vs  : List Ver

def toState (d0 : Dims) (s : StateFS) : Corrected.State := ⟨s.os, s.its, hist d0 s.vs⟩

def LoadFSS (s0 s1 : StateFS) : Prop := LoadFS s0.os s0.its s0.vs s1.os s1.its s1.vs

theorem chain_toState (d0 : Dims) :
    ∀ (s : StateFS) (ss : List StateFS), List.Chain LoadFSS s ss →
      List.Chain Corrected.LoadS (toState d0 s) (ss.map (toState d0))
  | _, [], _ => List.Chain.nil
  | s, x :: xs, hc => by
    have hc' := List.chain_cons.1 hc
    exact List.Chain.cons (load_of_loadFS d0 _ _ _ _ _ _ hc'.1) (chain_toState d0 x xs hc'.2)

theorem getLastD_map {α β : Type} (f : α → β) :
    ∀ (xs : List α) (a : α), (xs.map f).getLastD (f a) = f (xs.getLastD a)
  | [], _ => rfl
  | [x], _ => rfl
  | x :: y :: ys, a => by
    simp only [List.map_cons, List.getLastD_cons]
    have := getLastD_map f (y :: ys) x
    simpa [List.getLastD_cons] using this

/-- **The corrected model is always right, with backdating allowed.** Start from an empty
table. After any sequence of loads that meet `LoadFS`, the table equals a full refresh of the
latest load, where the full refresh reads the same (never rebuilt) snapshot. The source may
backdate any change: assumption 4 is gone. -/
theorem firstSeen_always (d0 : Dims) (s : StateFS) (ss : List StateFS)
    (hn : ∀ x ∈ s :: ss, (keys Corrected.Out.id (Corrected.buildS (toState d0 x))).Nodup)
    (hc : List.Chain LoadFSS s ss) :
    ∀ r, r ∈ Corrected.runAll [] (toState d0 s :: ss.map (toState d0)) ↔
      r ∈ Corrected.buildS (toState d0 (ss.getLastD s)) := by
  have hn' : ∀ x ∈ toState d0 s :: ss.map (toState d0), (keys Corrected.Out.id (Corrected.buildS x)).Nodup := by
    intro x hx
    rcases List.mem_cons.1 hx with rfl | hx
    · exact hn s (List.mem_cons_self _ _)
    · obtain ⟨y, hy, rfl⟩ := List.mem_map.1 hx
      exact hn y (List.mem_cons_of_mem _ hy)
  have h := Corrected.corrected_always (toState d0 s) (ss.map (toState d0)) hn' (chain_toState d0 s ss hc)
  rw [getLastD_map] at h
  exact h

/-! ## What D10 means on an example (checked by evaluation)

Product 1 costs 1100 at the baseline. An order is placed at time 10 and loaded at 12. At time
20 the loader brings in a rise to 1200 that the source dates back to time 5. -/

def d0 : Dims := ⟨fun _ => 1100, fun _ => 0⟩
def d1 : Dims := ⟨fun _ => 1200, fun _ => 0⟩

/-- First-seen dating: the order keeps the price known when it was placed (D10). -/
theorem backdated_not_restated : (hist d0 [⟨20, d1⟩] 10).price 1 = 1100 := rfl

/-- New orders get the new price. -/
theorem backdated_applies_forward : (hist d0 [⟨20, d1⟩] 25).price 1 = 1200 := rfl

/-- **The remaining risk.** Rebuilding the snapshot from the current source, dated by the
source's backdated `updated_at` (5), restates the order placed at 10: history moves. -/
theorem snapshot_rebuilt_restates :
    (hist d0 [⟨5, d1⟩] 10).price 1 ≠ (hist d0 [⟨20, d1⟩] 10).price 1 := by decide

end FirstSeen
end GreatBay
