WITH cohort_activity AS (
    SELECT p.cohort_month, f.order_month,
           COUNT(DISTINCT f.customer_unique_id) AS active_customers,
           SUM(f.revenue_cents) AS revenue_cents
    FROM order_fact f JOIN first_purchase p ON f.customer_unique_id=p.customer_unique_id
    JOIN analysis_months m ON f.order_month=m.month
    JOIN analysis_months cm ON p.cohort_month=cm.month
    GROUP BY p.cohort_month, f.order_month
), baseline AS (
    SELECT cohort_month, active_customers AS cohort_size, revenue_cents AS initial_cents
    FROM cohort_activity WHERE cohort_month=order_month
), grid AS (
    SELECT b.*, m.month AS order_month,
           (CAST(SUBSTR(m.month,1,4) AS INTEGER)-CAST(SUBSTR(b.cohort_month,1,4) AS INTEGER))*12
           + CAST(SUBSTR(m.month,6,2) AS INTEGER)-CAST(SUBSTR(b.cohort_month,6,2) AS INTEGER) AS month_number
    FROM baseline b CROSS JOIN analysis_months m WHERE m.month>=b.cohort_month
)
SELECT g.cohort_month, g.order_month, g.month_number, g.cohort_size,
       COALESCE(a.active_customers,0) AS active_customers,
       100.0*COALESCE(a.active_customers,0)/g.cohort_size AS retention_rate,
       100.0-100.0*COALESCE(a.active_customers,0)/g.cohort_size AS cohort_inactivity_rate,
       COALESCE(a.revenue_cents,0)/100.0 AS cohort_revenue,
       100.0*COALESCE(a.revenue_cents,0)/NULLIF(g.initial_cents,0) AS revenue_retention_rate
FROM grid g LEFT JOIN cohort_activity a
ON g.cohort_month=a.cohort_month AND g.order_month=a.order_month
ORDER BY g.cohort_month, g.month_number;
