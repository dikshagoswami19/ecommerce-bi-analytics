DROP TABLE IF EXISTS order_fact;
DROP TABLE IF EXISTS analysis_months;
DROP TABLE IF EXISTS first_purchase;
CREATE TABLE order_fact AS
WITH payment_totals AS (
    SELECT order_id, ROUND(SUM(payment_value) * 100, 0) AS revenue_cents
    FROM payments GROUP BY order_id
    HAVING COUNT(*) = COUNT(payment_value) AND MIN(payment_value) >= 0
)
SELECT o.order_id, c.customer_unique_id,
       o.order_purchase_timestamp AS purchase_date,
       SUBSTR(o.order_purchase_timestamp, 1, 7) AS order_month,
       CAST(p.revenue_cents AS INTEGER) AS revenue_cents
FROM orders o
JOIN customers c ON o.customer_id = c.customer_id
JOIN payment_totals p ON o.order_id = p.order_id
WHERE o.order_status = 'delivered'
  AND o.order_purchase_timestamp IS NOT NULL
  AND c.customer_unique_id IS NOT NULL;
CREATE UNIQUE INDEX idx_fact_order ON order_fact(order_id);
CREATE INDEX idx_fact_customer_month ON order_fact(customer_unique_id, order_month);
CREATE INDEX idx_fact_month ON order_fact(order_month);
CREATE TABLE first_purchase AS
SELECT customer_unique_id, MIN(order_month) AS cohort_month
FROM order_fact GROUP BY customer_unique_id;
CREATE UNIQUE INDEX idx_first_customer ON first_purchase(customer_unique_id);
CREATE TABLE analysis_months AS
WITH RECURSIVE months(month) AS (
    SELECT '2017-01' UNION ALL
    SELECT STRFTIME('%Y-%m', DATE(month || '-01', '+1 month'))
    FROM months WHERE month < '2018-07'
)
SELECT month FROM months;
CREATE UNIQUE INDEX idx_analysis_month ON analysis_months(month);
