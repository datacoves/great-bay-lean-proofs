{% snapshot snap_stores %}
{{ config(unique_key='id', strategy='timestamp', updated_at='updated_at', target_schema=target.schema) }}
select * from {{ source('ecom', 'raw_stores') }}
{% endsnapshot %}
