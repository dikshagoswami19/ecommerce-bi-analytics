SELECT ROUND(SUM(revenue_cents)/100.0, 2) AS revenue,
       COUNT(*) AS orders, COUNT(DISTINCT customer_unique_id) AS customers,
       ROUND(AVG(revenue_cents)/100.0, 2) AS average_order_value
FROM order_fact f JOIN analysis_months m ON f.order_month=m.month;
