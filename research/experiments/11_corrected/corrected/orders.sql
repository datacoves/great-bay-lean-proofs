{#
    The corrected `orders` model (Experiment 11). Proved correct, under five assumptions,
    in research/lean/GreatBay/Corrected.lean (`corrected_always`). Three changes:

    1. As-of joins (decision D9): price, supply cost and store name are those in effect
       when the order was placed, read from snapshots (timestamp strategy on updated_at).
    2. Selection by load stamp: an order is reprocessed when it, or any of its items, was
       loaded at or after the newest stamp in the table. Late items, late orders and
       corrected orders are all picked up.
    3. An empty table has no watermark, so every order is selected.

    The food/drink subtotal swap (F2) is left as it is, so the comparison isolates the
    incremental fixes.
#}
{{
    config(
        materialized = 'incremental',
        unique_key = 'order_id'
    )
}}

with

orders_src as (

    select * from {{ ref('inlet_orders') }}

),

order_items as (

    select
        order_id,
        product_id,
        loaded_at
    from {{ ref('inlet_order_items') }}

),

{% if is_incremental() %}
watermark as (

    select max(loaded_at) as w from {{ this }}

),
{% endif %}

selected_ids as (

    {% if is_incremental() %}
    select order_id from orders_src, watermark
    where watermark.w is null or orders_src.loaded_at >= watermark.w
    union
    select order_id from order_items, watermark
    where watermark.w is null or order_items.loaded_at >= watermark.w
    {% else %}
    select order_id from orders_src
    {% endif %}

),

{# DuckDB treats a CTE named like {{ this }} as recursive, hence `_set`. #}
orders_set as (

    select * from orders_src
    where order_id in (select order_id from selected_ids)

),

products as (

    select
        cast(sku as {{ dbt.type_string() }}) as product_id,
        (cast(price as {{ dbt.type_float() }}) / 100.0) as product_price,
        case when type = 'jaffle' then 1 else 0 end as is_food_item,
        case when type = 'beverage' then 1 else 0 end as is_drink_item,
        dbt_valid_from,
        dbt_valid_to
    from {{ ref('snap_products') }}

),

supplies as (

    select
        cast(sku as {{ dbt.type_string() }}) as product_id,
        (cast(cost as {{ dbt.type_float() }}) / 100.0) as supply_cost,
        dbt_valid_from,
        dbt_valid_to
    from {{ ref('snap_supplies') }}

),

locations as (

    select
        cast(id as {{ dbt.type_string() }}) as location_id,
        cast(name as {{ dbt.type_string() }}) as location_name,
        dbt_valid_from,
        dbt_valid_to
    from {{ ref('snap_stores') }}

),

selected_items as (

    select
        order_items.order_id,
        order_items.product_id,
        order_items.loaded_at,
        orders_set.ordered_at
    from order_items
    inner join orders_set
        on order_items.order_id = orders_set.order_id

),

order_items_summary as (

    select

        selected_items.order_id,

        sum(products.is_food_item) as count_food_items,
        sum(products.is_drink_item) as count_drink_items,
        count(*) as count_items,
        sum(
            case
                when products.is_food_item = 1 then products.product_price
                else 0
            end
        ) as subtotal_drink_items,
        sum(
            case
                when products.is_drink_item = 1 then products.product_price
                else 0
            end
        ) as subtotal_food_items,
        sum(products.product_price) as subtotal,
        max(selected_items.loaded_at) as items_loaded_at

    from selected_items
    left join products
        on selected_items.product_id = products.product_id
        and selected_items.ordered_at >= products.dbt_valid_from
        and (products.dbt_valid_to is null or selected_items.ordered_at < products.dbt_valid_to)
    group by 1

),

order_supplies_summary as (

    select

        selected_items.order_id,
        sum(supplies.supply_cost) as order_cost

    from selected_items
    left join supplies
        on selected_items.product_id = supplies.product_id
        and selected_items.ordered_at >= supplies.dbt_valid_from
        and (supplies.dbt_valid_to is null or selected_items.ordered_at < supplies.dbt_valid_to)
    group by 1

),

joined as (

    select

        orders_set.* exclude (loaded_at),

        order_items_summary.count_food_items,
        order_items_summary.count_drink_items,
        order_items_summary.count_items,

        order_items_summary.subtotal_drink_items,
        order_items_summary.subtotal_food_items,
        order_items_summary.subtotal,

        order_supplies_summary.order_cost,
        locations.location_name,

        greatest(
            orders_set.loaded_at,
            coalesce(order_items_summary.items_loaded_at, orders_set.loaded_at)
        ) as loaded_at

    from orders_set

    left join order_items_summary
        on orders_set.order_id = order_items_summary.order_id
    left join order_supplies_summary
        on orders_set.order_id = order_supplies_summary.order_id
    left join locations
        on orders_set.location_id = locations.location_id
        and orders_set.ordered_at >= locations.dbt_valid_from
        and (locations.dbt_valid_to is null or orders_set.ordered_at < locations.dbt_valid_to)

),

final as (

    select

        *,
        count_food_items > 0 as is_food_order,
        count_drink_items > 0 as is_drink_order

    from joined

)

select * from final
