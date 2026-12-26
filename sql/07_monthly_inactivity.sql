WITH activity AS (
    SELECT DISTINCT f.customer_unique_id, f.order_month
    FROM order_fact f JOIN analysis_months m ON f.order_month=m.month
)
SELECT a.order_month AS previous_month,
       STRFTIME('%Y-%m', DATE(a.order_month||'-01','+1 month')) AS followup_month,
       COUNT(*) AS active_customers,
       SUM(CASE WHEN b.customer_unique_id IS NULL THEN 1 ELSE 0 END) AS inactive_customers,
       100.0*SUM(CASE WHEN b.customer_unique_id IS NULL THEN 1 ELSE 0 END)/COUNT(*) AS inactivity_rate
FROM activity a
JOIN analysis_months m ON m.month=STRFTIME('%Y-%m', DATE(a.order_month||'-01','+1 month'))
LEFT JOIN activity b ON a.customer_unique_id=b.customer_unique_id AND b.order_month=m.month
GROUP BY a.order_month ORDER BY a.order_month;
