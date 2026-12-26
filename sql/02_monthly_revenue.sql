WITH monthly AS (
    SELECT m.month AS order_month, COALESCE(SUM(f.revenue_cents),0)/100.0 AS revenue,
           COUNT(f.order_id) AS orders, COUNT(DISTINCT f.customer_unique_id) AS customers,
           AVG(f.revenue_cents)/100.0 AS average_order_value
    FROM analysis_months m LEFT JOIN order_fact f ON m.month=f.order_month
    GROUP BY m.month
), lagged AS (
    SELECT *, LAG(revenue) OVER (ORDER BY order_month) AS previous_revenue
    FROM monthly
)
SELECT *, 100.0*(revenue-previous_revenue)/NULLIF(previous_revenue,0) AS growth_pct
FROM lagged ORDER BY order_month;
