# Prices as of the order date

Product prices and supply costs change a few times a year. Today `orders` prices every order at
the current price, so last year's revenue moves whenever a price changes. Finance wants each order
to keep the price and supply cost in effect when it was placed, and wants past revenue to stop
moving. The product team sometimes enters a price change after the fact ("this applied from the
first of the month"); `raw_products` and `raw_supplies` carry `updated_at` for each change, and the
loader adds `loaded_at` to every raw row.

`orders` must stay incremental (it is rebuilt hourly). Update the model, add anything else it
needs (snapshots are fine), and add whatever dbt tests you think it needs.
