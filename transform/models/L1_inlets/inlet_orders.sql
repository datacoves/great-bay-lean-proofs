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
        cast(ordered_at as {{ dbt.type_timestamp() }}) as ordered_at
    from source

)

select * from renamed
