import GreatBay.Incremental

/-!
# Ingestion timestamps (Phase 7, Experiment 06)

The same model, read differently: `Row.t` is `loaded_at` instead of `ordered_at`,
and the filter is `where loaded_at >= (select max(loaded_at) from {{ this }})`,
which is `incRun 0`. Nothing new is assumed; the assumptions in `README.md` still
apply, with "timestamp" meaning the load stamp.

`ingest_correct_iff` specialises `run_correct_iff`: a run is correct exactly when
every new or changed row is stamped at or after the target's newest stamp. That is
a property of the loader, not of the dbt model, and the examples show the two
loader behaviours that break it.
-/

namespace GreatBay

/-- On a non-empty target with newest stamp `w`, one run with the ingestion
filter equals a full refresh if and only if every new or changed source row is
stamped at or after `w`. -/
theorem ingest_correct_iff (tgt src : Table) (w : Nat) (hw : maxT tgt = some w)
    (hs : (ids src).Nodup) (ht : (ids tgt).Nodup)
    (hsub : ∀ r ∈ tgt, r.id ∈ ids src) :
    (∀ r, r ∈ incRun 0 tgt src ↔ r ∈ src) ↔ (∀ r ∈ src, r ∉ tgt → w ≤ r.t) := by
  unfold incRun
  rw [run_correct_iff _ tgt src hs ht hsub]
  simp [Covered, passes, hw]

/-- With timestamps, revenue matches whenever the loader stamps monotonically. -/
theorem ingest_revenue_correct (tgt src : Table) (w : Nat) (hw : maxT tgt = some w)
    (hs : (ids src).Nodup) (ht : (ids tgt).Nodup)
    (hsub : ∀ r ∈ tgt, r.id ∈ ids src) (hmono : ∀ r ∈ src, r ∉ tgt → w ≤ r.t) :
    revenue (incRun 0 tgt src) = revenue src := by
  apply revenue_correct _ tgt src hs ht hsub
  unfold Covered
  intro r hr hnt
  simp [passes, hw, hmono r hr hnt]

-- Stamps are seconds. The target was last loaded at 900.

/-- F1 fixed: the order placed long ago but loaded at 950 is picked up. -/
def ing_tgt : Table := [⟨1, 900, 5000⟩]
def ing_late_src : Table := [⟨1, 900, 5000⟩, ⟨2, 950, 2226⟩]
theorem ingest_late_order_kept : incRun 0 ing_tgt ing_late_src = ing_late_src := by decide

/-- Straggler: extracted at 700, committed after the load stamped 900. Dropped. -/
def ing_straggler_src : Table := [⟨1, 900, 5000⟩, ⟨2, 700, 2226⟩]
theorem ingest_straggler_dropped :
    revenue ing_straggler_src - revenue (incRun 0 ing_tgt ing_straggler_src) = 2226 := by decide

/-- A correction that keeps its old stamp (in-place update): ignored, like F7. -/
def ing_corr_tgt : Table := [⟨1, 900, 5000⟩, ⟨2, 700, 300⟩]
def ing_unstamped_src : Table := [⟨1, 900, 5000⟩, ⟨2, 700, 1572⟩]
theorem ingest_unstamped_ignored :
    revenue ing_unstamped_src - revenue (incRun 0 ing_corr_tgt ing_unstamped_src) = 1272 := by decide

/-- The same correction restamped when reloaded: picked up. -/
def ing_restamped_src : Table := [⟨1, 900, 5000⟩, ⟨2, 960, 1572⟩]
theorem ingest_restamped_kept :
    incRun 0 ing_corr_tgt ing_restamped_src = [⟨1, 900, 5000⟩, ⟨2, 960, 1572⟩] := by decide

end GreatBay
