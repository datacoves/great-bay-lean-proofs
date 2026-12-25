{% snapshot snap_products %}
{{ config(unique_key='sku', strategy='timestamp', updated_at='updated_at', target_schema=target.schema) }}
select * from {{ source('ecom', 'raw_products') }}
{% endsnapshot %}
