-- D11: a closed period is never rewritten. Its orders count and total must equal what was
-- recorded at close. With adjustments booked in later periods, this is exactly the check that
-- the period's revenue has not drifted (Settle.lean, stable_iff_orders_total). A late change
-- must arrive as an adjustment instead.
with closed as (

    select cast(period as date) as period, order_count, order_total
    from {{ source('research', 'raw_period_close') }}
    where state = 'closed'

),

now as (

    select cast(date_trunc('month', ordered_at) as date) as period,
           count(*) as order_count, sum(order_total) as order_total
    from {{ ref('orders') }}
    group by 1

)

select closed.period, closed.order_count as count_at_close, now.order_count as count_now,
       closed.order_total as total_at_close, now.order_total as total_now
from closed
left join now on now.period = closed.period
where now.order_count is distinct from closed.order_count
   or round(now.order_total, 2) is distinct from round(closed.order_total, 2)
