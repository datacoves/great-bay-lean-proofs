{#
    Experiment 15 (D10): corrections to past orders are separate records, dated when booked.
    The orders model never reads them, so neither an incremental run nor a full refresh can
    overwrite or double-count them.
#}
select
    cast(id as {{ dbt.type_string() }}) as adjustment_id,
    cast(order_id as {{ dbt.type_string() }}) as order_id,
    cast(amount as {{ dbt.type_numeric() }}) as amount,
    cast(booked_at as {{ dbt.type_timestamp() }}) as booked_at,
    cast(loaded_at as {{ dbt.type_timestamp() }}) as loaded_at
from {{ source('research', 'raw_adjustments') }}
