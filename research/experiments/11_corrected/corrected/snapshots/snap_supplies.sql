{% snapshot snap_supplies %}
{{ config(unique_key='supply_key', strategy='timestamp', updated_at='updated_at', target_schema=target.schema) }}
select id || '|' || sku as supply_key, * from {{ source('ecom', 'raw_supplies') }}
{% endsnapshot %}
