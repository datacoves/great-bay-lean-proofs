-- Fails when an order is missing from the table and is stamped earlier than what's already there.
select
    source.order_id,
    source.loaded_at
from {{ ref('inlet_orders') }} as source
left join {{ ref('orders') }} as target
    on source.order_id = target.order_id
where target.order_id is null
    and source.loaded_at < (
        select max(loaded_at) from {{ ref('orders') }}
    )
