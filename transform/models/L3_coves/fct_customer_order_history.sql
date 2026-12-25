with orders as (
    select
        order_id,
        customer_id,
        ordered_at
    from {{ ref('inlet_orders') }}
),

history as (
    select
        customer_id,
        order_id,
        ordered_at,
        lag(ordered_at) over (
            partition by customer_id order by ordered_at
        ) as previous_order_at,
        row_number() over (
            partition by customer_id, order_id order by ordered_at
        ) as order_sequence
    from orders    
)

select

    customer_id,
    order_id,
    ordered_at,
    previous_order_at,
    order_sequence

from history
