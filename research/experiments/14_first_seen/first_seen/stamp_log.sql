{#
    Experiment 14 (Phase 10b): every load stamp the project has seen, for order and item rows
    and for the dimension rows the snapshots read, with the run that first saw it.
    assert_dims_loaded_at_forward reads it.
#}
{{
    config(
        materialized = 'incremental',
        unique_key = ['row_kind', 'row_id', 'loaded_at']
    )
}}

with rows_now as (

    select 'order' as row_kind, cast(id as varchar) as row_id, loaded_at from {{ source('ecom', 'raw_orders') }}
    union all
    select 'item', cast(id as varchar), loaded_at from {{ source('ecom', 'raw_items') }}
    union all
    select 'product', cast(sku as varchar), loaded_at from {{ source('ecom', 'raw_products') }}
    union all
    select 'supply', cast(id as varchar) || '/' || cast(sku as varchar), loaded_at from {{ source('ecom', 'raw_supplies') }}
    union all
    select 'store', cast(id as varchar), loaded_at from {{ source('ecom', 'raw_stores') }}

)

select
    rows_now.*,
    cast('{{ run_started_at.strftime("%Y-%m-%d %H:%M:%S.%f") }}' as {{ dbt.type_timestamp() }}) as first_seen_at
from rows_now
{% if is_incremental() %}
where not exists (
    select 1 from {{ this }} as seen
    where seen.row_kind = rows_now.row_kind
      and seen.row_id = rows_now.row_id
      and seen.loaded_at = rows_now.loaded_at
)
{% endif %}
