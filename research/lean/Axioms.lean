import GreatBay.Incremental
import GreatBay.Ingest
import GreatBay.Assumptions
import GreatBay.Joins
import GreatBay.Corrected
import GreatBay.Fingerprint
import GreatBay.Dedup
import GreatBay.FirstSeen
import GreatBay.Settle
import GreatBay.Items
open GreatBay
#print axioms run_correct_iff
#print axioms changeDetection_correct
#print axioms revenue_correct
#print axioms f1_revenue_short
#print axioms f5_lookback
#print axioms f7_revenue_short
#print axioms f8_stuck
#print axioms ingest_correct_iff
#print axioms ingest_revenue_correct
#print axioms ingest_late_order_kept
#print axioms ingest_straggler_dropped
#print axioms ingest_unstamped_ignored
#print axioms ingest_restamped_kept
#print axioms deleted_kept
#print axioms deleted_never_full_refresh
#print axioms deleted_revenue_over
#print axioms deleted_holds_watermark
#print axioms dup_same_load
#print axioms dup_later
#print axioms run_correct_iffG
#print axioms changeDetectionG_correct
#print axioms runWith_is_generic
#print axioms build_filter
#print axioms joined_run_correct_iff
#print axioms joined_stale
#print axioms late_items_missed
#print axioms late_items_lookback_caught
#print axioms price_change_mixed
#print axioms rename_mixed
#print axioms Corrected.corrected_step
#print axioms Corrected.first_run
#print axioms Corrected.incRun_nodup
#print axioms Corrected.runAll_correct
#print axioms Corrected.corrected_always
#print axioms Corrected.late_items_fixed
#print axioms Corrected.change_as_of
#print axioms Corrected.backdated_breaks
#print axioms GreatBay.Fingerprint.fp_perm
#print axioms GreatBay.Fingerprint.extra_rows_caught
#print axioms GreatBay.Fingerprint.missing_rows_caught
#print axioms GreatBay.Fingerprint.swap_caught
#print axioms GreatBay.Fingerprint.two_swaps_can_cancel
#print axioms GreatBay.Fingerprint.bucket_sum
#print axioms GreatBay.Corrected.latest_nodup
#print axioms GreatBay.Corrected.latest_iff
#print axioms GreatBay.Corrected.mem_ids_latest
#print axioms GreatBay.Corrected.corrected_always_dedup
#print axioms GreatBay.FirstSeen.hist_append_after
#print axioms GreatBay.FirstSeen.asOf_of_firstSeen
#print axioms GreatBay.FirstSeen.load_of_loadFS
#print axioms GreatBay.FirstSeen.firstSeen_always
#print axioms GreatBay.FirstSeen.backdated_not_restated
#print axioms GreatBay.FirstSeen.backdated_applies_forward
#print axioms GreatBay.FirstSeen.snapshot_rebuilt_restates
#print axioms GreatBay.Settle.adjTotal_append_later
#print axioms GreatBay.Settle.closed_period_stable
#print axioms GreatBay.Settle.stable_iff_orders_total
#print axioms GreatBay.Settle.adjustment_lands_in_booking_period
#print axioms GreatBay.Settle.restating_moves_closed_period
#print axioms GreatBay.Items.items_step
#print axioms GreatBay.Items.items_first_run
#print axioms GreatBay.Items.items_always
#print axioms GreatBay.Items.refund_drops_item
#print axioms GreatBay.Items.edit_unstamped_missed
