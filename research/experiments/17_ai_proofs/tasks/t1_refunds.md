# Refunds and returns on order items

Our point-of-sale system now lets staff refund or return a single item from an order while the
rest of the order stands. The loader brings this in as a new `status` column on `raw_items`
(`active`, `refunded` or `returned`), and it updates the item row in place when the status
changes. Every raw orders and items row also carries `loaded_at`, the time the loader wrote it.

Finance wants `orders` to reflect this: refunded and returned items should not count toward an
order's item counts, subtotals or cost. `orders` must stay incremental; the table is large and is
rebuilt hourly. Update the model and add whatever dbt tests you think it needs.
