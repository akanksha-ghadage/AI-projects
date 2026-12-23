CREATE OR REPLACE TABLE dim_product AS
SELECT product_id, any_value(product_name) AS product_name,
       any_value(category) AS category, any_value(department) AS department
FROM stg_order_lines GROUP BY product_id ORDER BY product_id;

CREATE OR REPLACE TABLE fact_order_lines AS
SELECT line_id, order_id, product_id, quantity,
       round(gross_sales, 2) AS gross_sales, round(discount, 2) AS discount,
       round(net_sales, 2) AS net_sales, round(profit, 2) AS profit
FROM stg_order_lines ORDER BY line_id;

-- One row per order. A cancelled order is never counted as on time or late.
-- Orders from 2 Oct 2017 have one line each and a different product mix,
-- so trends use only the period before that (comparable = 1).
CREATE OR REPLACE TABLE fact_orders AS
SELECT
    order_id,
    any_value(customer_id)                        AS customer_id,
    any_value(order_ts)                           AS order_ts,
    any_value(order_ts)::DATE                     AS order_date,
    any_value(ship_ts)::DATE                      AS ship_date,
    any_value(order_ts)::DATE + any_value(promised_days)::INTEGER AS promised_date,
    any_value(ship_mode)                          AS ship_mode,
    any_value(promised_days)                      AS promised_days,
    any_value(actual_days)                        AS actual_days,
    any_value(order_status)                       AS order_status,
    any_value(market)                             AS market,
    any_value(region)                             AS region,
    any_value(country)                            AS country,
    any_value(segment)                            AS segment,
    (any_value(delivery_status) = 'Shipping canceled')::INTEGER AS is_cancelled,
    (any_value(delivery_status) <> 'Shipping canceled'
        AND any_value(actual_days) > any_value(promised_days))::INTEGER AS is_late,
    (any_value(order_ts)::DATE < DATE '2017-10-02')::INTEGER AS comparable,
    count(*)                                      AS line_count,
    round(sum(net_sales), 2)                      AS net_sales,
    round(sum(profit), 2)                         AS profit
FROM stg_order_lines
GROUP BY order_id
ORDER BY order_id;
