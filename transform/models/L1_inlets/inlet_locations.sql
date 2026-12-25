
with source as (

    select * from {{ source('ecom', 'raw_stores') }}
    where opened_at <= {{ var('truncate_timespan_to') }}

),

renamed as (

    select
        cast(id as {{ dbt.type_string() }}) as location_id,
        cast(name as {{ dbt.type_string() }}) as location_name,
        cast(tax_rate as {{ dbt.type_float() }}) as tax_rate,
        cast(opened_at as {{ dbt.type_timestamp() }}) as opened_at
    from source

)

select * from renamed
