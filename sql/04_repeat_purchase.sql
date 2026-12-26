WITH frequency AS (
    SELECT customer_unique_id, COUNT(*) AS order_count
    FROM order_fact f JOIN analysis_months m ON f.order_month=m.month
    GROUP BY customer_unique_id
)
SELECT COUNT(*) AS customers,
       SUM(CASE WHEN order_count>1 THEN 1 ELSE 0 END) AS repeat_customers,
       100.0*SUM(CASE WHEN order_count>1 THEN 1 ELSE 0 END)/NULLIF(COUNT(*),0) AS repeat_rate
FROM frequency;
