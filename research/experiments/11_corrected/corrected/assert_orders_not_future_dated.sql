-- Assumption 4 (in part): no order is placed after it was loaded. A future-dated order
-- would join to dimension versions that may still change (G4).
select order_id, ordered_at, loaded_at
from {{ ref('orders') }}
where ordered_at > loaded_at
