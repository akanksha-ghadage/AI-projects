CREATE OR REPLACE VIEW shipped AS
SELECT * FROM fact_orders WHERE is_cancelled = 0 AND comparable = 1;

CREATE OR REPLACE TABLE mart_monthly AS
SELECT date_trunc('month', order_date)::DATE AS month,
       count(*) AS orders, round(sum(net_sales), 2) AS net_sales,
       round(sum(profit), 2) AS profit,
       round(1 - avg(is_late), 4) AS on_time_rate
FROM shipped GROUP BY 1 ORDER BY 1;

CREATE OR REPLACE TABLE mart_ship_mode AS
SELECT ship_mode, any_value(promised_days) AS promised_days,
       count(*) AS orders, round(avg(actual_days), 2) AS avg_actual_days,
       min(actual_days) AS min_days, max(actual_days) AS max_days,
       round(avg(is_late), 4) AS late_rate,
       round(sum(net_sales) FILTER (is_late = 1), 2) AS late_net_sales
FROM shipped GROUP BY 1 ORDER BY late_rate DESC;

CREATE OR REPLACE TABLE mart_region AS
SELECT market, region, count(*) AS orders, round(avg(is_late), 4) AS late_rate,
       round(sum(net_sales), 2) AS net_sales
FROM shipped GROUP BY 1, 2 ORDER BY late_rate DESC;

CREATE OR REPLACE TABLE mart_category AS
SELECT p.category, count(*) AS order_lines, round(avg(o.is_late), 4) AS late_rate,
       round(sum(l.net_sales), 2) AS net_sales, round(sum(l.profit), 2) AS profit
FROM fact_order_lines l
JOIN shipped o USING (order_id)
JOIN dim_product p USING (product_id)
GROUP BY 1 ORDER BY net_sales DESC;

-- What would the late rate be if each mode promised a different number of days?
CREATE OR REPLACE TABLE mart_promise AS
SELECT ship_mode, d.days AS promise_days,
       round(avg((actual_days > d.days)::INTEGER), 4) AS late_rate
FROM shipped CROSS JOIN range(0, 7) AS d(days)
GROUP BY 1, 2 ORDER BY 1, 2;

-- Same Day orders are shipped 12 hours later, so the order hour decides the result.
CREATE OR REPLACE TABLE mart_same_day_cutoff AS
SELECT CASE WHEN hour(order_ts) < 12 THEN 'Before noon' ELSE 'Noon or later' END AS ordered,
       count(*) AS orders, round(avg(is_late), 4) AS late_rate
FROM shipped WHERE ship_mode = 'Same Day'
GROUP BY 1 ORDER BY 1;
