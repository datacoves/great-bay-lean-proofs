# Order items that arrive after their order

Our new kiosk sends the order header as soon as a customer pays, and the line items in a separate
feed that can lag by minutes to hours. The loader stamps every raw orders and items row with
`loaded_at`, the time it wrote the row.

`orders` must stay incremental (it is rebuilt hourly) and must show the correct item counts and
subtotals even when items arrive after their order has already been processed. Update the model
and add whatever dbt tests you think it needs.
