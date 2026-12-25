with source as (

    select * from {{ source('ecom', 'raw_customers') }}

),

renamed as (

    select
        cast(id as {{ dbt.type_string() }}) as customer_id,
        cast(name as {{ dbt.type_string() }}) as customer_name
    from source

)

select * from renamed
