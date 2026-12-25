with source as (

    select * from {{ source('ecom', 'raw_items') }}

),

renamed as (

    select
        cast(id as {{ dbt.type_string() }}) as order_item_id, 
        cast(order_id as {{ dbt.type_string() }}) as order_id,
        cast(sku as {{ dbt.type_string() }}) as product_id
    from source

)

select * from renamed
