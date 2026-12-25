import GreatBay.Corrected

/-!
# Adjustments and closed periods (Phase 10b, second half; decisions D10 and D11)

D10: past orders are never restated automatically; a correction to them is booked as a
separate adjustment, dated when it was booked. D11: each period is re-extracted once when its
settle window ends, then closed; after close, a late change is booked as an adjustment and
flagged, never applied silently.

This file states what those two rules buy, for reported revenue by period:

* `closed_period_stable`: once a period is closed, if its orders are unchanged and every new
  adjustment is booked in a later period, the period's revenue never changes.
* `stable_iff_orders_total`: with adjustments booked later, a closed period's revenue is
  unchanged **exactly when** its orders total is unchanged. So the dbt check that compares a
  closed period's orders total with the total recorded at close
  (`assert_closed_periods_unchanged`) is exactly the check for revenue drift.
* `adjustment_lands_in_booking_period`: on an example, a correction to an August order booked
  in September changes September's revenue and leaves August's alone.

Revenue here is orders plus adjustments. Periods are any function of time (`per`), e.g. the
month of `ordered_at` for orders and of `booked_at` for adjustments.
-/

namespace GreatBay
namespace Settle

open Corrected

/-- An adjustment record, dated when it was booked (D10). -/
structure Adj where
  booked : Nat
  amt    : Int
deriving DecidableEq, Repr

/-- Orders total for period `p`. -/
def ordersTotal (per : Nat → Nat) (rows : List Corrected.Out) (p : Nat) : Int :=
  ((rows.filter (fun r => per r.t == p)).map (fun r => (r.amt : Int))).sum

/-- Adjustments total for period `p`, by booking time. -/
def adjTotal (per : Nat → Nat) (adjs : List Adj) (p : Nat) : Int :=
  ((adjs.filter (fun a => per a.booked == p)).map Adj.amt).sum

/-- Reported revenue for period `p`: orders placed in it plus adjustments booked in it. -/
def revenue (per : Nat → Nat) (rows : List Corrected.Out) (adjs : List Adj) (p : Nat) : Int :=
  ordersTotal per rows p + adjTotal per adjs p

/-- Adjustments booked in later periods do not touch period `p`. -/
theorem adjTotal_append_later (per : Nat → Nat) (adjs new : List Adj) (p : Nat)
    (hnew : ∀ a ∈ new, p < per a.booked) :
    adjTotal per (adjs ++ new) p = adjTotal per adjs p := by
  have hf : new.filter (fun a => per a.booked == p) = [] := by
    rw [List.filter_eq_nil_iff]
    intro a ha
    have := hnew a ha
    simp only [beq_iff_eq]
    omega
  simp only [adjTotal, List.filter_append, hf, List.append_nil]

/-- **A closed period's revenue never changes**, as long as its orders are unchanged and
every new adjustment is booked in a later period. -/
theorem closed_period_stable (per : Nat → Nat) (rows0 rows1 : List Corrected.Out)
    (adjs new : List Adj) (p : Nat)
    (hrows : rows1.filter (fun r => per r.t == p) = rows0.filter (fun r => per r.t == p))
    (hnew : ∀ a ∈ new, p < per a.booked) :
    revenue per rows1 (adjs ++ new) p = revenue per rows0 adjs p := by
  simp only [revenue, ordersTotal, hrows, adjTotal_append_later per adjs new p hnew]

/-- **The close check is exactly the drift check.** With new adjustments booked in later
periods, a closed period's revenue is unchanged iff its orders total is unchanged. -/
theorem stable_iff_orders_total (per : Nat → Nat) (rows0 rows1 : List Corrected.Out)
    (adjs new : List Adj) (p : Nat) (hnew : ∀ a ∈ new, p < per a.booked) :
    revenue per rows1 (adjs ++ new) p = revenue per rows0 adjs p ↔
      ordersTotal per rows1 p = ordersTotal per rows0 p := by
  simp only [revenue, adjTotal_append_later per adjs new p hnew]
  omega

/-! ## Example (checked by evaluation)

Periods are months: times 0–29 are month 0 (August), 30–59 month 1 (September). An August
order of 1802 cents is corrected to 2438 after August closes. Booked as an adjustment of
+636 on day 40, August stays at 1802 and September gains 636. -/

def month (t : Nat) : Nat := t / 30

def aug : List Corrected.Out := [⟨1, 10, 1802, 2, none, 0, 12⟩]

theorem adjustment_lands_in_booking_period :
    revenue month aug [⟨40, 636⟩] 0 = 1802 ∧ revenue month aug [⟨40, 636⟩] 1 = 636 := by
  decide

/-- Applying the same correction to the order instead moves August: the close check sees it. -/
theorem restating_moves_closed_period :
    ordersTotal month [⟨1, 10, 2438, 2, none, 0, 40⟩] 0 ≠ ordersTotal month aug 0 := by
  decide

end Settle
end GreatBay
