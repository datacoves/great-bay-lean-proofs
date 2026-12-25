{#
    Experiment 13 (Phase 10a): every order and order item row the project has seen, with the
    run that first saw it. assert_loaded_at_forward reads it to check assumption 1 (load
    stamps move forward) on every run. `orders` depends on this model, so the check runs,
    and blocks, before orders is built.
#}
{{
    config(
        materialized = 'incremental',
        unique_key = ['row_kind', 'row_id', 'loaded_at']
    )
}}

with rows_now as (

    select 'order' as row_kind, order_id as row_id, loaded_at from {{ ref('inlet_orders') }}
    union all
    select 'item' as row_kind, order_item_id as row_id, loaded_at from {{ ref('inlet_order_items') }}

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
