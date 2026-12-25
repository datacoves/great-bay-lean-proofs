import GreatBay.Incremental

/-!
# Breaking assumptions 1 and 2 (Phase 7, Experiment 07)

`run_correct_iff` assumes one row per order (assumption 1) and that every order in
the target is still in the source (assumption 2, no deletions). This file shows
what happens when either one fails. Nothing here is a new assumption; these
theorems describe the model outside the conditions the main theorem needs.
-/

namespace GreatBay

/-- No deletions, any filter: a row whose order has been deleted from the source
stays in the target after the run. The run only replaces orders it selects, and
it can only select orders that are in the source. -/
theorem deleted_kept (p : Row → Bool) (tgt src : Table) (r : Row)
    (hr : r ∈ tgt) (hdel : r.id ∉ ids src) : r ∈ runWith p tgt src := by
  unfold runWith upsert
  apply List.mem_append_left
  rw [List.mem_filter]
  refine ⟨hr, ?_⟩
  have : r.id ∉ ids (src.filter p) := by
    intro h
    apply hdel
    rw [mem_ids] at h ⊢
    obtain ⟨x, hx, hxid⟩ := h
    exact ⟨x, (List.mem_filter.mp hx).1, hxid⟩
  simp [this]

/-- So an incremental table with a deleted order never equals a full refresh,
whatever the filter. -/
theorem deleted_never_full_refresh (p : Row → Bool) (tgt src : Table) (r : Row)
    (hr : r ∈ tgt) (hdel : r.id ∉ ids src) :
    ¬ (∀ x, x ∈ runWith p tgt src ↔ x ∈ src) := by
  intro h
  have hs := (h r).1 (deleted_kept p tgt src r hr hdel)
  exact hdel ((mem_ids).2 ⟨r, hs, rfl⟩)

-- Amounts are cents; 636 is one order of the cheapest product with tax.

/-- An old order purged upstream: still counted. Revenue 636 cents too high. -/
def del_tgt : Table := [⟨1, 200, 636⟩, ⟨2, 1000, 636⟩]
def del_src : Table := [⟨2, 1000, 636⟩]
theorem deleted_revenue_over : revenue (incRun 0 del_tgt del_src) - revenue del_src = 636 := by decide

/-- The newest order purged: it keeps holding the watermark at 1000, so a late
order at 900 (newer than anything left in the source) is dropped. -/
def delnew_tgt : Table := [⟨1, 200, 636⟩, ⟨2, 1000, 636⟩]
def delnew_src : Table := [⟨1, 200, 636⟩, ⟨3, 900, 636⟩]
theorem deleted_holds_watermark : incRun 0 delnew_tgt delnew_src = delnew_tgt := by decide

/-- One order delivered twice in the same load: incremental equals full refresh,
and both count it twice. "Incremental = full refresh" is the wrong specification
once the source breaks assumption 1. -/
def dup_tgt : Table := [⟨1, 100, 636⟩]
def dup_src : Table := [⟨1, 100, 636⟩, ⟨2, 200, 636⟩, ⟨2, 200, 636⟩]
theorem dup_same_load : incRun 0 dup_tgt dup_src = dup_src ∧ revenue dup_src = 3 * 636 := by decide

/-- An old order delivered again later: incremental keeps one copy, a full
refresh two. -/
def duplate_tgt : Table := [⟨1, 200, 636⟩, ⟨2, 1000, 636⟩]
def duplate_src : Table := [⟨1, 200, 636⟩, ⟨2, 1000, 636⟩, ⟨1, 200, 636⟩]
theorem dup_later : (incRun 0 duplate_tgt duplate_src).length = 2 ∧ duplate_src.length = 3 := by decide

end GreatBay
