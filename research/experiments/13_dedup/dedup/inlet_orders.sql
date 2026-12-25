{#
    Experiment 13 (Phase 10a): the L1 inlet for orders, with duplicates removed.

    Raw orders are append-only: a replayed or corrected order arrives as a new row. The
    inlet keeps, for each order, the row with the latest loaded_at. Proved in
    research/lean/GreatBay/Dedup.lean (`latest_iff`). Two different rows of one order with
    the same loaded_at cannot be settled here; assert_raw_orders_no_conflicting_versions
    fails on them.
#}
with source as (

    select * from {{ source('ecom', 'raw_orders') }}
    where ordered_at <= {{ var('truncate_timespan_to') }}

),

renamed as (

    select
        cast(id as {{ dbt.type_string() }}) as order_id,
        cast(store_id as {{ dbt.type_string() }}) as location_id,
        cast(customer as {{ dbt.type_string() }}) as customer_id,
        (cast(order_total as {{ dbt.type_float() }}) / 100.0) as order_total,
        (cast(tax_paid as {{ dbt.type_float() }}) / 100.0) as tax_paid,
        cast(ordered_at as {{ dbt.type_timestamp() }}) as ordered_at,
        cast(loaded_at as {{ dbt.type_timestamp() }}) as loaded_at
    from source

)

select * from renamed
qualify row_number() over (partition by order_id order by loaded_at desc) = 1
