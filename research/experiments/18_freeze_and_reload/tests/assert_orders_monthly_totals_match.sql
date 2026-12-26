with source as (

    select
        date_trunc('month', ordered_at) as order_month,
        count(*) as orders,
        sum(cast(order_total as decimal(18, 2))) as revenue
    from {{ ref('inlet_orders') }}
    group by 1

),

target as (

    select
        date_trunc('month', ordered_at) as order_month,
        count(*) as orders,
        sum(cast(order_total as decimal(18, 2))) as revenue
    from {{ ref('orders') }}
    group by 1

)

select
    coalesce(source.order_month, target.order_month) as order_month,
    source.orders as source_orders,
    target.orders as target_orders,
    source.revenue as source_revenue,
    target.revenue as target_revenue
from source
full outer join target
    on source.order_month = target.order_month
where source.orders is distinct from target.orders
    or source.revenue is distinct from target.revenue
