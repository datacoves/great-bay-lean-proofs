with source as (

    select * from {{ source('ecom', 'raw_supplies') }}

),

renamed as (

    select

        {{ dbt_utils.generate_surrogate_key(['id', 'sku']) }} as supply_uuid,
        cast(id as {{ dbt.type_string() }}) as supply_id,
        cast(sku as {{ dbt.type_string() }}) as product_id,
        cast(name as {{ dbt.type_string() }}) as supply_name,
        (cast(cost as {{ dbt.type_float() }}) / 100.0) as supply_cost,
        cast(perishable as {{ dbt.type_boolean() }})  as is_perishable_supply
    from source

)

select * from renamed
