import GreatBay.Incremental

/-!
# Great Bay `orders` with its joins (Phase 8c)

`Incremental.lean` treats the per-row transform as the identity and argues (README
assumption 5) that "the same transform runs on both paths, so it cannot make them differ".
That argument is wrong for `orders.sql`: the transform reads four more tables (order items,
products, supplies, locations). Between two runs those tables change, and the incremental
path keeps rows built from their old contents. Experiment 10 shows it in dbt (F19).

This file drops assumption 5 for the joins. It models:
* an order: id, `ordered_at`, `order_total` (cents), location id;
* order items: (order id, product id);
* the dimension tables, as lookups: product price (cents) by product id, and location
  name by location id (names are coded as numbers). Supply cost works like price and is
  not modelled separately;
* the output row of `orders.sql`: the order's own columns, the item count, the subtotal
  (`none` when the order has no items, as the left join gives NULL), the location name.

dbt applies the watermark filter to the orders table and then joins only the selected
orders. `incRunJ` does the same.

The general theorem (`run_correct_iffG`) is `run_correct_iff` with the row type and the key
made parameters; `runWith_is_generic` checks the original is the special case.
-/

namespace GreatBay

/-! ## The general theorem, for any row type -/

section Generic
variable {α : Type} [DecidableEq α] (key : α → Nat)

def keys (s : List α) : List Nat := s.map key

def upsertG (tgt delta : List α) : List α :=
  tgt.filter (fun r => !decide (key r ∈ keys key delta)) ++ delta

def runWithG (p : α → Bool) (tgt src : List α) : List α :=
  upsertG key tgt (src.filter p)

def CoveredG (p : α → Bool) (tgt src : List α) : Prop :=
  ∀ r ∈ src, r ∉ tgt → p r = true

omit [DecidableEq α] in
theorem eq_of_key : ∀ (s : List α), (keys key s).Nodup →
    ∀ {a b : α}, a ∈ s → b ∈ s → key a = key b → a = b
  | [], _, _, _, ha, _, _ => by simp at ha
  | x :: xs, h, a, b, ha, hb, e => by
    simp only [keys, List.map_cons, List.nodup_cons] at h
    obtain ⟨hx, hxs⟩ := h
    simp only [List.mem_cons] at ha hb
    rcases ha with rfl | ha <;> rcases hb with rfl | hb
    · rfl
    · exact absurd (by rw [e]; exact List.mem_map_of_mem key hb) hx
    · exact absurd (by rw [← e]; exact List.mem_map_of_mem key ha) hx
    · exact eq_of_key xs hxs ha hb e

omit [DecidableEq α] in
theorem mem_keys {s : List α} {i : Nat} : i ∈ keys key s ↔ ∃ r ∈ s, key r = i := by
  simp [keys, List.mem_map]

omit [DecidableEq α] in
/-- `run_correct_iff` for any row type with a key: one run gives exactly the
full-refresh table if and only if every new or changed row passes the filter. -/
theorem run_correct_iffG (p : α → Bool) (tgt src : List α)
    (hs : (keys key src).Nodup) (ht : (keys key tgt).Nodup)
    (hsub : ∀ r ∈ tgt, key r ∈ keys key src) :
    (∀ r, r ∈ runWithG key p tgt src ↔ r ∈ src) ↔ CoveredG p tgt src := by
  constructor
  · intro h r hr hnt
    have hm := (h r).2 hr
    simp only [runWithG, upsertG, List.mem_append, List.mem_filter] at hm
    rcases hm with ⟨hrt, _⟩ | ⟨_, hp⟩
    · exact absurd hrt hnt
    · exact hp
  · intro hcov r
    simp only [runWithG, upsertG, List.mem_append, List.mem_filter,
      Bool.not_eq_true', decide_eq_false_iff_not]
    constructor
    · rintro (⟨hrt, hnd⟩ | ⟨hrs, _⟩)
      · obtain ⟨r', hr's, hid⟩ := (mem_keys key).1 (hsub r hrt)
        have hp' : p r' = false := by
          cases hq : p r' with
          | false => rfl
          | true =>
            exact absurd ((mem_keys key).2 ⟨r', List.mem_filter.2 ⟨hr's, hq⟩, hid⟩) hnd
        have hr't : r' ∈ tgt := by
          refine Classical.byContradiction fun hn => ?_
          have := hcov r' hr's hn
          rw [hp'] at this
          exact Bool.false_ne_true this
        have : r' = r := eq_of_key key tgt ht hr't hrt hid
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
        obtain ⟨r'', hr''d, hid⟩ := (mem_keys key).1 hd
        have hr''s := (List.mem_filter.1 hr''d).1
        have hp'' := (List.mem_filter.1 hr''d).2
        have : r'' = r := eq_of_key key src hs hr''s hrs hid
        rw [this, hq] at hp''
        exact Bool.false_ne_true hp''

/-- Comparing every row of the full-refresh output with the target always meets the
batch condition. -/
theorem changeDetectionG_correct (tgt src : List α)
    (hs : (keys key src).Nodup) (ht : (keys key tgt).Nodup)
    (hsub : ∀ r ∈ tgt, key r ∈ keys key src) :
    ∀ r, r ∈ runWithG key (fun r => !decide (r ∈ tgt)) tgt src ↔ r ∈ src :=
  (run_correct_iffG key _ tgt src hs ht hsub).2 (by intro r _ hn; simp [hn])

end Generic

/-- The Phase 4 model is the special case with `Row` and `Row.id`. -/
theorem runWith_is_generic (p : Row → Bool) (tgt src : Table) :
    runWith p tgt src = runWithG Row.id p tgt src := rfl

/-! ## The joined model -/

structure Order where
  id  : Nat
  t   : Nat   -- ordered_at
  amt : Nat   -- order_total, cents (from the source, not computed from items)
  loc : Nat   -- location_id
deriving DecidableEq, Repr

structure Item where
  order : Nat   -- order_id
  sku   : Nat   -- product_id
deriving DecidableEq, Repr

/-- The dimension tables at one moment, as lookups. -/
structure Dims where
  price : Nat → Nat   -- product price, cents
  name  : Nat → Nat   -- location name, coded

/-- One output row of `orders.sql`. -/
structure Out where
  id       : Nat
  t        : Nat
  amt      : Nat
  items    : Nat
  subtotal : Option Nat   -- `none`: no items, the left join gives NULL (F4)
  name     : Nat
deriving DecidableEq, Repr

def enrich (its : List Item) (d : Dims) (o : Order) : Out :=
  let mine := its.filter (fun i => i.order == o.id)
  { id := o.id, t := o.t, amt := o.amt, items := mine.length,
    subtotal := if mine.isEmpty then none
                else some ((mine.map (fun i => d.price i.sku)).foldr (· + ·) 0),
    name := d.name o.loc }

/-- The model on a full refresh: every order, joined to the current items and dimensions. -/
def build (os : List Order) (its : List Item) (d : Dims) : List Out :=
  os.map (enrich its d)

def maxTO : List Out → Option Nat
  | [] => none
  | r :: rs =>
    match maxTO rs with
    | none => some r.t
    | some m => some (max r.t m)

/-- The watermark filter on a timestamp (lookback `L`), as in `passes`. -/
def passesT (L : Nat) (w : Option Nat) (t : Nat) : Bool :=
  match w with
  | none => false
  | some m => decide (m ≤ t + L)

/-- One incremental run of `orders.sql`: filter the orders by `ordered_at` against the
target's watermark, join only the selected orders, then delete+insert on `order_id`. -/
def incRunJ (L : Nat) (tgt : List Out) (os : List Order) (its : List Item) (d : Dims) :
    List Out :=
  upsertG Out.id tgt (build (os.filter (fun o => passesT L (maxTO tgt) o.t)) its d)

/-- Filtering orders before the join is the same as filtering output rows after it,
because the filter reads only `ordered_at`, which the join copies unchanged. -/
theorem build_filter (q : Nat → Bool) (os : List Order) (its : List Item) (d : Dims) :
    build (os.filter (fun o => q o.t)) its d = (build os its d).filter (fun r => q r.t) := by
  induction os with
  | nil => rfl
  | cons o os ih =>
    simp only [build] at ih ⊢
    by_cases h : q o.t = true
    · simp [List.filter_cons, h, ih, enrich]
    · simp [List.filter_cons, h, ih, enrich]

theorem incRunJ_eq (L : Nat) (tgt : List Out) (os : List Order) (its : List Item) (d : Dims) :
    incRunJ L tgt os its d =
      runWithG Out.id (fun r => passesT L (maxTO tgt) r.t) tgt (build os its d) := by
  simp only [incRunJ, runWithG, build_filter]

/-- **Main theorem for the joins.** Assume one row per order in the source and the
target, and no deleted orders. One incremental run of `orders.sql` gives exactly the
full-refresh table if and only if every order whose *joined* row is new or changed passes
the `ordered_at` filter. A joined row changes when its items, a product price or its
location's name changes, none of which moves `ordered_at`. -/
theorem joined_run_correct_iff (L : Nat) (tgt : List Out) (os : List Order)
    (its : List Item) (d : Dims)
    (hs : (keys Out.id (build os its d)).Nodup) (ht : (keys Out.id tgt).Nodup)
    (hsub : ∀ r ∈ tgt, r.id ∈ keys Out.id (build os its d)) :
    (∀ r, r ∈ incRunJ L tgt os its d ↔ r ∈ build os its d) ↔
      CoveredG (fun r : Out => passesT L (maxTO tgt) r.t) tgt (build os its d) := by
  rw [incRunJ_eq]
  exact run_correct_iffG Out.id _ tgt (build os its d) hs ht hsub

/-- The contrapositive, the form the defects take: if some order's joined row changed
and the order is older than the watermark (minus the lookback), the run is wrong,
whatever else happens. -/
theorem joined_stale (L : Nat) (tgt : List Out) (os : List Order) (its : List Item)
    (d : Dims) (r : Out) (hr : r ∈ build os its d) (hnt : r ∉ tgt)
    (hp : passesT L (maxTO tgt) r.t = false) :
    ¬ ∀ x, x ∈ incRunJ L tgt os its d ↔ x ∈ build os its d := by
  intro h
  have := (h r).2 hr
  rw [incRunJ_eq] at this
  simp only [runWithG, upsertG, List.mem_append, List.mem_filter] at this
  rcases this with ⟨hrt, _⟩ | ⟨_, hq⟩
  · exact hnt hrt
  · rw [hp] at hq; exact Bool.false_ne_true hq

/-! ## The defects of Experiment 10, as examples (checked by evaluation)

Times are minutes, amounts cents. Product 2 costs 1100 (a jaffle), product 5 costs 500
(a drink). Location 1 is named 10; the rename makes it 11. -/

def d0 : Dims := { price := fun s => if s = 2 then 1100 else 500, name := fun _ => 10 }
def dPrice : Dims := { price := fun s => if s = 2 then 1200 else 500, name := fun _ => 10 }
def dRename : Dims := { price := d0.price, name := fun l => if l = 1 then 11 else 10 }

def oA : Order := ⟨1, 990, 1802, 1⟩    -- the order whose items arrive late
def oB : Order := ⟨2, 1000, 1802, 1⟩   -- a later order: moves the watermark past oA
def oC : Order := ⟨3, 1010, 1802, 1⟩   -- the next run's new order
def itemsOf (o : Nat) : List Item := [⟨o, 2⟩, ⟨o, 5⟩]

/-- Late order items: `oA` was loaded with no items; its items arrive with the next
run. The run keeps `oA` with no items and a NULL subtotal; a full refresh has 2 items
and 1600. -/
def lateTgt : List Out := build [oA, oB] (itemsOf 2) d0
theorem late_items_missed :
    (incRunJ 0 lateTgt [oA, oB, oC] (itemsOf 1 ++ itemsOf 2 ++ itemsOf 3) d0).find? (·.id = 1)
      = some ⟨1, 990, 1802, 0, none, 10⟩ ∧
    (build [oA, oB, oC] (itemsOf 1 ++ itemsOf 2 ++ itemsOf 3) d0).find? (·.id = 1)
      = some ⟨1, 990, 1802, 2, some 1600, 10⟩ := by decide

/-- With a lookback that reaches back to `oA`, the same items are picked up. -/
theorem late_items_lookback_caught :
    (incRunJ 10 lateTgt [oA, oB, oC] (itemsOf 1 ++ itemsOf 2 ++ itemsOf 3) d0).find? (·.id = 1)
      = some ⟨1, 990, 1802, 2, some 1600, 10⟩ := by decide

/-- A product price change: orders loaded before it keep the old price; a full refresh
restates them. `order_total` is unchanged on both paths: only the computed subtotal
differs, by 100 cents on `oA`. -/
def priceTgt : List Out := build [oA, oB] (itemsOf 1 ++ itemsOf 2) d0
theorem price_change_mixed :
    (incRunJ 0 priceTgt [oA, oB, oC] (itemsOf 1 ++ itemsOf 2 ++ itemsOf 3) dPrice).map Out.subtotal
      = [some 1600, some 1700, some 1700] ∧
    (build [oA, oB, oC] (itemsOf 1 ++ itemsOf 2 ++ itemsOf 3) dPrice).map Out.subtotal
      = [some 1700, some 1700, some 1700] := by decide

/-- A renamed location: the table ends up with both names for the same location. -/
theorem rename_mixed :
    (incRunJ 0 priceTgt [oA, oB, oC] (itemsOf 1 ++ itemsOf 2 ++ itemsOf 3) dRename).map Out.name
      = [10, 11, 11] := by decide

end GreatBay
