SELECT f.revenue_cents/100.0 AS order_value
FROM order_fact f JOIN analysis_months m ON f.order_month=m.month;
