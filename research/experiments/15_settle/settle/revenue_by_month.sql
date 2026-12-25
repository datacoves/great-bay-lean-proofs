{#
    Experiment 15: reported revenue by month = orders placed in the month + adjustments booked
    in it (Settle.lean, `revenue`). A closed month changes only if its orders change, which
    assert_closed_periods_unchanged checks (`stable_iff_orders_total`).
#}
with order_months as (

    select date_trunc('month', ordered_at) as period, sum(order_total) as orders_total
    from {{ ref('orders') }}
    group by 1

),

adjustment_months as (

    select date_trunc('month', booked_at) as period, sum(amount) as adjustments_total
    from {{ ref('adjustments') }}
    group by 1

)

select
    coalesce(o.period, a.period) as period,
    coalesce(o.orders_total, 0) as orders_total,
    coalesce(a.adjustments_total, 0) as adjustments_total,
    coalesce(o.orders_total, 0) + coalesce(a.adjustments_total, 0) as revenue
from order_months as o
full outer join adjustment_months as a on o.period = a.period
