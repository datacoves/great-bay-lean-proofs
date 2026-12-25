-- Assumption 1: every row first seen in this run is stamped at or after the newest
-- loaded_at seen in earlier runs. A row stamped behind would be skipped by the watermark.
with log as (

    select * from {{ ref('order_load_log') }}

),

this_run as (

    select max(first_seen_at) as started from log

),

earlier as (

    select max(loaded_at) as newest from log, this_run
    where log.first_seen_at < this_run.started

)

select log.row_kind, log.row_id, log.loaded_at, earlier.newest as newest_earlier_stamp
from log, this_run, earlier
where log.first_seen_at = this_run.started
  and log.loaded_at < earlier.newest
