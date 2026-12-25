with source as (

    select * from {{ source('ecom', 'raw_products') }}

),

renamed as (

    select
        cast(sku as {{ dbt.type_string() }}) as product_id,
        cast(name as {{ dbt.type_string() }}) as product_name,
        cast(type as {{ dbt.type_string() }}) as product_type,
        cast(description as {{ dbt.type_string() }}) as product_description,
        (cast(price as {{ dbt.type_float() }}) / 100.0) as product_price,
        case
            when type = 'jaffle' then 1
            else 0
        end as is_food_item,
        case
            when type = 'beverage' then 1
            else 0
        end as is_drink_item
    from source

)

select * from renamed
