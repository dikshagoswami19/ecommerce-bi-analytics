SELECT (SELECT COUNT(*) FROM orders WHERE order_status='delivered') AS delivered_raw_clean,
       (SELECT COUNT(*) FROM order_fact) AS delivered_with_valid_customer_date_payment,
       (SELECT COUNT(*) FROM order_fact f JOIN analysis_months m ON f.order_month=m.month) AS analyzed_orders,
       (SELECT COUNT(*) FROM items i LEFT JOIN orders o ON i.order_id=o.order_id WHERE o.order_id IS NULL) AS orphan_items,
       (SELECT COUNT(*) FROM payments p LEFT JOIN orders o ON p.order_id=o.order_id WHERE o.order_id IS NULL) AS orphan_payments,
       (SELECT COUNT(*) FROM items WHERE price IS NULL OR price<0) AS invalid_item_prices;
