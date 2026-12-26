SELECT m.month AS order_month,
       COALESCE(SUM(CASE WHEN p.cohort_month=m.month THEN f.revenue_cents ELSE 0 END),0)/100.0 AS new_revenue,
       COALESCE(SUM(CASE WHEN p.cohort_month<m.month THEN f.revenue_cents ELSE 0 END),0)/100.0 AS returning_revenue
FROM analysis_months m LEFT JOIN order_fact f ON m.month=f.order_month
LEFT JOIN first_purchase p ON f.customer_unique_id=p.customer_unique_id
GROUP BY m.month ORDER BY m.month;
