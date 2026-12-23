-- Every check returns the number of rows that break the rule.
-- FAIL stops the build. WARN is a known limit of the data that the reader should know.
CREATE OR REPLACE TABLE dq_checks AS
SELECT 'C01' AS id, 'FAIL' AS severity, 'Order lines lost or added between raw and model' AS rule,
       abs((SELECT count(*) FROM stg_order_lines) - (SELECT count(*) FROM fact_order_lines)) AS failing
UNION ALL SELECT 'C02', 'FAIL', 'Duplicate order line ids',
       (SELECT count(*) - count(DISTINCT line_id) FROM fact_order_lines)
UNION ALL SELECT 'C03', 'FAIL', 'Orders whose net sales differ from the sum of their lines',
       (SELECT count(*) FROM fact_orders o JOIN
            (SELECT order_id, sum(net_sales) AS s FROM fact_order_lines GROUP BY 1) l USING (order_id)
        WHERE abs(o.net_sales - l.s) > 0.05)
UNION ALL SELECT 'C04', 'FAIL', 'Orders with more than one mode, date or status across lines',
       (SELECT count(*) FROM (SELECT order_id FROM stg_order_lines GROUP BY 1
        HAVING count(DISTINCT (ship_mode, order_ts, ship_ts, delivery_status, region)) > 1))
UNION ALL SELECT 'C05', 'FAIL', 'Lines where gross sales minus discount is not net sales',
       (SELECT count(*) FROM stg_order_lines WHERE abs(gross_sales - discount - net_sales) > 0.02)
UNION ALL SELECT 'C06', 'FAIL', 'Orders shipped before they were placed',
       (SELECT count(*) FROM fact_orders WHERE ship_date < order_date)
UNION ALL SELECT 'C07', 'FAIL', 'Recorded shipping days differ from the two dates',
       (SELECT count(*) FROM fact_orders WHERE date_diff('day', order_date, ship_date) <> actual_days)
UNION ALL SELECT 'C08', 'FAIL', 'Source late flag disagrees with the rebuilt late flag',
       (SELECT count(*) FROM stg_order_lines s JOIN fact_orders o USING (order_id)
        WHERE s.source_late_flag <> o.is_late)
UNION ALL SELECT 'C09', 'FAIL', 'Cancelled shipping does not match cancelled or suspected fraud status',
       (SELECT count(*) FROM fact_orders
        WHERE is_cancelled <> (order_status IN ('CANCELED', 'SUSPECTED_FRAUD'))::INTEGER)
UNION ALL SELECT 'W01', 'WARN', 'No stock information: every product has the same status, so stock-outs cannot be measured',
       (SELECT CASE WHEN count(DISTINCT product_status) = 1 THEN count(*) ELSE 0 END FROM stg_order_lines)
UNION ALL SELECT 'W02', 'WARN', 'Orders after 1 Oct 2017 (one line each, new product mix), left out of trends',
       (SELECT count(*) FROM fact_orders WHERE comparable = 0)
UNION ALL SELECT 'W03', 'WARN', 'Orders shipped while payment is still marked pending',
       (SELECT count(*) FROM fact_orders WHERE order_status = 'PENDING_PAYMENT' AND is_cancelled = 0)
UNION ALL SELECT 'W04', 'WARN', 'Order lines sold at a loss',
       (SELECT count(*) FROM fact_order_lines WHERE profit < 0);
