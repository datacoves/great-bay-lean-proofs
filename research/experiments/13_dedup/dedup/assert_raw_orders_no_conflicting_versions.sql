-- Two different rows of one order with the same loaded_at: the L1 dedup cannot tell which
-- is current. Exact copies are fine (they collapse to one row). Runs before orders is built.
-- depends_on: {{ ref('inlet_orders') }}
select id, loaded_at, count(*) as versions
from (select distinct * from {{ source('ecom', 'raw_orders') }}) as versions
group by id, loaded_at
having count(*) > 1
