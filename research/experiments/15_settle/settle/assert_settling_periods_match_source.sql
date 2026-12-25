-- D11: when a period's settle window ends, it is re-extracted once from the source and
-- compared row by row with `orders` before it is closed. This catches what per-run checks
-- cannot, e.g. an order hard-deleted at the source without a delete marker.
-- In this experiment the raw table holds the source's current state, so the re-extract is
-- the raw rows of the period. Totals are compared in cents: `orders` stores a float.
with settling as (

    select cast(period as date) as period
    from {{ source('research', 'raw_period_close') }}
    where state = 'settling'

),

extract as (

    select cast(id as varchar) as order_id, cast(order_total as bigint) as order_cents
    from {{ source('ecom', 'raw_orders') }}
    where cast(date_trunc('month', cast(ordered_at as timestamp)) as date) in (select period from settling)

),

warehouse as (

    select cast(order_id as varchar) as order_id, cast(round(order_total * 100) as bigint) as order_cents
    from {{ ref('orders') }}
    where cast(date_trunc('month', ordered_at) as date) in (select period from settling)

)

select coalesce(e.order_id, w.order_id) as order_id,
       e.order_cents as source_cents, w.order_cents as warehouse_cents
from extract as e
full outer join warehouse as w on e.order_id = w.order_id
where e.order_id is null or w.order_id is null or e.order_cents <> w.order_cents
