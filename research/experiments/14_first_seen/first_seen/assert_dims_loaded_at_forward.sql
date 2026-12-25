-- Phase 10b (FirstSeen.lean, LoadFS.snapAppend): a dimension version first seen in this run
-- must be stamped strictly after every order and item stamp seen in earlier runs. The
-- snapshots date each version by this stamp, so a version stamped behind would reach back
-- to orders already in the table.
with log as (

    select * from {{ ref('stamp_log') }}

),

this_run as (

    select max(first_seen_at) as started from log

),

earlier as (

    select max(loaded_at) as newest from log, this_run
    where log.first_seen_at < this_run.started
      and log.row_kind in ('order', 'item')

)

select log.row_kind, log.row_id, log.loaded_at, earlier.newest as newest_earlier_stamp
from log, this_run, earlier
where log.first_seen_at = this_run.started
  and log.row_kind in ('product', 'supply', 'store')
  and log.loaded_at <= earlier.newest
