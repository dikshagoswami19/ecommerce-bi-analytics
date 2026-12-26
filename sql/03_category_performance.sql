WITH sales AS (
    SELECT COALESCE(c.product_category_name_english,p.product_category_name,'Unknown') AS category,
           SUM(i.price) AS merchandise_sales, COUNT(*) AS item_count
    FROM items i JOIN order_fact f ON i.order_id=f.order_id
    JOIN analysis_months m ON f.order_month=m.month
    LEFT JOIN products p ON i.product_id=p.product_id
    LEFT JOIN categories c ON p.product_category_name=c.product_category_name
    WHERE i.price IS NOT NULL AND i.price >= 0 GROUP BY 1
)
SELECT *, DENSE_RANK() OVER (ORDER BY merchandise_sales DESC) AS sales_rank
FROM sales ORDER BY sales_rank, category;
