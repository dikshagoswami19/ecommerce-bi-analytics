"""Olist capstone | Diksha Goswami
Run: python analysis.py --data data --output .
With a ZIP: python analysis.py --data archive.zip --output ecommerce-bi-analytics
Python 3.12 recommended. See README generated after execution.
"""
# === Imports and project settings ===
import argparse
import sqlite3
import zipfile
import shutil
import tempfile
from pathlib import Path
import numpy as np
import pandas as pd
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import seaborn as sns

REQUIREMENTS = """numpy==2.3.5
pandas==2.2.3
matplotlib==3.10.8
seaborn==0.13.2
"""
SOURCE = "https://www.kaggle.com/datasets/olistbr/brazilian-ecommerce"
FILES = {
    "customers": "olist_customers_dataset.csv",
    "orders": "olist_orders_dataset.csv",
    "items": "olist_order_items_dataset.csv",
    "payments": "olist_order_payments_dataset.csv",
    "products": "olist_products_dataset.csv",
    "categories": "product_category_name_translation.csv",
}
KEYS = {"customers": ["customer_id"], "orders": ["order_id"],
        "items": ["order_id", "order_item_id"], "payments": ["order_id", "payment_sequential"],
        "products": ["product_id"], "categories": ["product_category_name"]}
REQUIRED = {
    "customers": ["customer_id", "customer_unique_id"],
    "orders": ["order_id", "customer_id", "order_status", "order_purchase_timestamp"],
    "items": ["order_id", "order_item_id", "product_id", "price"],
    "payments": ["order_id", "payment_sequential", "payment_value"],
    "products": ["product_id", "product_category_name"],
    "categories": ["product_category_name", "product_category_name_english"],
}

# === SQL: clean analytical tables, aggregate queries and cohort calendar ===
BASE_SQL = """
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
    SELECT '{start}' UNION ALL
    SELECT STRFTIME('%Y-%m', DATE(month || '-01', '+1 month'))
    FROM months WHERE month < '{end}'
)
SELECT month FROM months;
CREATE UNIQUE INDEX idx_analysis_month ON analysis_months(month);
"""
QUERIES = {
"01_business_kpis": """
SELECT ROUND(SUM(revenue_cents)/100.0, 2) AS revenue,
       COUNT(*) AS orders, COUNT(DISTINCT customer_unique_id) AS customers,
       ROUND(AVG(revenue_cents)/100.0, 2) AS average_order_value
FROM order_fact f JOIN analysis_months m ON f.order_month=m.month;
""",
"02_monthly_revenue": """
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
""",
"03_category_performance": """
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
""",
"04_repeat_purchase": """
WITH frequency AS (
    SELECT customer_unique_id, COUNT(*) AS order_count
    FROM order_fact f JOIN analysis_months m ON f.order_month=m.month
    GROUP BY customer_unique_id
)
SELECT COUNT(*) AS customers,
       SUM(CASE WHEN order_count>1 THEN 1 ELSE 0 END) AS repeat_customers,
       100.0*SUM(CASE WHEN order_count>1 THEN 1 ELSE 0 END)/NULLIF(COUNT(*),0) AS repeat_rate
FROM frequency;
""",
"05_new_returning_revenue": """
SELECT m.month AS order_month,
       COALESCE(SUM(CASE WHEN p.cohort_month=m.month THEN f.revenue_cents ELSE 0 END),0)/100.0 AS new_revenue,
       COALESCE(SUM(CASE WHEN p.cohort_month<m.month THEN f.revenue_cents ELSE 0 END),0)/100.0 AS returning_revenue
FROM analysis_months m LEFT JOIN order_fact f ON m.month=f.order_month
LEFT JOIN first_purchase p ON f.customer_unique_id=p.customer_unique_id
GROUP BY m.month ORDER BY m.month;
""",
"06_cohort_retention": """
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
""",
"07_monthly_inactivity": """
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
""",
"08_monthly_category_sales": """
SELECT f.order_month,
       COALESCE(c.product_category_name_english,p.product_category_name,'Unknown') AS category,
       SUM(i.price) AS merchandise_sales
FROM items i JOIN order_fact f ON i.order_id=f.order_id
JOIN analysis_months m ON f.order_month=m.month
LEFT JOIN products p ON i.product_id=p.product_id
LEFT JOIN categories c ON p.product_category_name=c.product_category_name
WHERE i.price IS NOT NULL AND i.price>=0 GROUP BY 1,2 ORDER BY 1,2;
""",
"09_order_value_distribution": """
SELECT f.revenue_cents/100.0 AS order_value
FROM order_fact f JOIN analysis_months m ON f.order_month=m.month;
""",
"10_coverage_audit": """
SELECT (SELECT COUNT(*) FROM orders WHERE order_status='delivered') AS delivered_raw_clean,
       (SELECT COUNT(*) FROM order_fact) AS delivered_with_valid_customer_date_payment,
       (SELECT COUNT(*) FROM order_fact f JOIN analysis_months m ON f.order_month=m.month) AS analyzed_orders,
       (SELECT COUNT(*) FROM items i LEFT JOIN orders o ON i.order_id=o.order_id WHERE o.order_id IS NULL) AS orphan_items,
       (SELECT COUNT(*) FROM payments p LEFT JOIN orders o ON p.order_id=o.order_id WHERE o.order_id IS NULL) AS orphan_payments,
       (SELECT COUNT(*) FROM items WHERE price IS NULL OR price<0) AS invalid_item_prices;
"""
}

# === Data ingestion, quality and SQLite ===
def find_csv(data, filename):
    matches = sorted(data.rglob(filename))
    if len(matches) != 1:
        raise ValueError(f"Expected exactly one {filename} inside {data}; found {len(matches)}.")
    return matches[0]

def extract_required(archive, target):
    """Read only the six named CSVs; no unsafe extraction of arbitrary paths."""
    target.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(archive) as z:
        for name in FILES.values():
            matches = [s for s in z.namelist() if Path(s).name == name and not s.endswith("/")]
            if len(matches) != 1:
                raise ValueError(f"ZIP must contain exactly one {name}; found {len(matches)}.")
            with z.open(matches[0]) as src, (target/name).open("wb") as dst:
                shutil.copyfileobj(src, dst)

def load_data(data, out):
    tables, audit, nulls = {}, [], []
    for table, filename in FILES.items():
        df = pd.read_csv(find_csv(data, filename), low_memory=False)
        missing = set(REQUIRED[table])-set(df.columns)
        if missing:
            raise ValueError(f"{table}: missing columns {missing}")
        for col in df.columns:
            nulls.append({"table":table,"column":col,"missing":int(df[col].isna().sum()),"dtype":str(df[col].dtype)})
        row = {"table":table,"raw_rows":len(df),"columns":len(df.columns),
               "missing_cells":int(df.isna().sum().sum()),"exact_duplicates":int(df.duplicated().sum())}
        df = df.drop_duplicates().copy()
        if df[KEYS[table]].isna().any().any() or df.duplicated(KEYS[table]).any():
            raise ValueError(f"{table}: null or duplicate primary key after exact deduplication.")
        invalid = 0
        if table == "orders":
            df["order_purchase_timestamp"] = pd.to_datetime(df["order_purchase_timestamp"],errors="coerce")
            invalid = int(df["order_purchase_timestamp"].isna().sum())
            df["order_purchase_timestamp"] = df["order_purchase_timestamp"].dt.strftime("%Y-%m-%d %H:%M:%S")
        if table in ("items","payments"):
            col = "price" if table=="items" else "payment_value"
            df[col] = pd.to_numeric(df[col], errors="coerce").replace([np.inf,-np.inf],np.nan)
            invalid = int((df[col].isna() | (df[col]<0)).sum())
        row.update({"clean_rows":len(df),"invalid_dates_or_amounts":invalid})
        audit.append(row)
        tables[table] = df
    pd.DataFrame(audit).to_csv(out/"data_quality_report.csv", index=False)
    pd.DataFrame(nulls).to_csv(out/"column_quality_report.csv", index=False)
    return tables

def run_sql(tables, root, start, end):
    sql_dir, out = root/"sql", root/"outputs"
    db = root/"ecommerce.db"
    # Rebuild every run; no stale views or tables. Indexed physical order_fact avoids slow re-joins.
    with tempfile.TemporaryDirectory(prefix="olist-db-") as tmp:
        scratch_db = Path(tmp)/"ecommerce.db"
        conn = sqlite3.connect(scratch_db)
        try:
            for name, df in tables.items():
                print(f"Loading SQL table: {name}", flush=True)
                df.to_sql(name,conn,if_exists="replace",index=False)
            conn.executescript("""
            CREATE UNIQUE INDEX idx_customers_id ON customers(customer_id);
            CREATE UNIQUE INDEX idx_products_id ON products(product_id);
            CREATE UNIQUE INDEX idx_categories_name ON categories(product_category_name);
            CREATE UNIQUE INDEX idx_orders_id ON orders(order_id);
            CREATE INDEX idx_payments_order ON payments(order_id);
            CREATE INDEX idx_items_order ON items(order_id);
            """)
            base = BASE_SQL.format(start=start,end=end)
            (sql_dir/"00_order_fact.sql").write_text(base.strip()+"\n",encoding="utf-8")
            conn.executescript(base)
            results = {}
            for name, query in QUERIES.items():
                print(f"Running {name}",flush=True)
                (sql_dir/f"{name}.sql").write_text(query.strip()+"\n",encoding="utf-8")
                results[name] = pd.read_sql_query(query,conn)
                # Do not publish per-order data: use aggregate descriptive statistics instead.
                if name != "09_order_value_distribution":
                    results[name].to_csv(out/f"{name}.csv",index=False)
            duplicates = conn.execute("SELECT COUNT(*)-COUNT(DISTINCT order_id) FROM order_fact").fetchone()[0]
            if duplicates != 0:
                raise AssertionError("Order fact is not one row per order")
            conn.commit()
        finally:
            conn.close()
        shutil.copyfile(scratch_db, db)
    return results

# === Python EDA, anomaly diagnostics and charts ===
def save_plot(fig, out, name):
    fig.tight_layout()
    fig.savefig(out/f"{name}.png", dpi=150, bbox_inches="tight")
    plt.close(fig)

def analyze(results, out):
    monthly = results["02_monthly_revenue"].copy()
    k = results["01_business_kpis"].iloc[0]
    if int(k.orders)==0 or not np.isfinite(k.revenue) or k.revenue<=0:
        raise ValueError("No positive delivered revenue in the analysis window. Check dates and inputs.")
    cohorts = results["06_cohort_retention"]
    if cohorts.empty:
        raise ValueError("No new customer cohorts in the selected window.")
    rep = results["04_repeat_purchase"].iloc[0]
    returning = results["05_new_returning_revenue"]
    categories = results["03_category_performance"]
    churn = results["07_monthly_inactivity"]
    values = results["09_order_value_distribution"]["order_value"]
    # Anomaly baseline uses only past months, not the observed month.
    a = monthly.copy()
    hist = a["revenue"].shift(1).rolling(6,min_periods=3)
    a["rolling_mean"] = hist.mean()
    a["rolling_std"] = hist.std()
    a["z_score"] = (a["revenue"]-a["rolling_mean"])/a["rolling_std"].replace(0,np.nan)
    a["flag"] = a["z_score"].abs()>2
    a["order_growth_pct"] = a["orders"].pct_change(fill_method=None).replace([np.inf,-np.inf],np.nan)*100
    a["aov_growth_pct"] = a["average_order_value"].pct_change(fill_method=None).replace([np.inf,-np.inf],np.nan)*100
    a["revenue_change"] = a["revenue"].diff()
    # Exact additive bridge: change in orders times prior AOV + new orders times AOV change.
    a["volume_effect"] = a["orders"].diff()*a["average_order_value"].shift(1)
    a["aov_effect"] = a["orders"]*a["average_order_value"].diff()
    a.to_csv(out/"revenue_anomalies.csv",index=False)
    flagged = a.loc[a.flag].copy()
    flagged.to_csv(out/"anomaly_diagnostics.csv",index=False)
    # Compare item-price category sales for anomalous months with the preceding month.
    cat_month = results["08_monthly_category_sales"]
    pivot = cat_month.pivot(index="order_month",columns="category",values="merchandise_sales")
    pivot = pivot.reindex(monthly["order_month"]).fillna(0)
    changes = pivot.diff()
    category_drivers = []
    for month in flagged.order_month:
        if month in changes.index:
            delta = changes.loc[month].dropna()
            for category in delta.abs().nlargest(5).index:
                category_drivers.append({"order_month":month,"category":category,"merchandise_sales_change":delta[category]})
    pd.DataFrame(category_drivers,columns=["order_month","category","merchandise_sales_change"]).to_csv(out/"anomaly_category_drivers.csv",index=False)
    stats = values.describe(percentiles=[.25,.5,.75,.95,.99]).to_frame("order_value_BRL")
    stats.loc["skewness"] = values.skew()
    stats.to_csv(out/"order_value_statistics.csv")
    # Chart settings
    sns.set_theme(style="whitegrid",palette="deep")
    def timeseries(columns,title,ylabel,filename,kind="line"):
        fig, ax = plt.subplots(figsize=(12,5))
        df = columns.set_index("order_month")
        df.plot(ax=ax,kind=kind,**({"marker":"o"} if kind=="line" else {}))
        ax.set(title=title,xlabel="Purchase month",ylabel=ylabel)
        ax.tick_params(axis="x",rotation=45)
        save_plot(fig,out,filename)
    timeseries(monthly[["order_month","revenue"]],"Monthly delivered-order payment revenue","Revenue (BRL)","monthly_revenue")
    timeseries(monthly[["order_month","growth_pct"]],"Month-over-month revenue growth","Growth (%)","revenue_growth","bar")
    fig, ax = plt.subplots(figsize=(10,6))
    top = categories.head(10)
    ax.barh(top.category,top.merchandise_sales,color="#397e9a")
    ax.invert_yaxis()
    ax.set(title="Top 10 product categories",xlabel="Item merchandise sales (BRL)",ylabel="Category")
    save_plot(fig,out,"top_categories")
    fig, ax = plt.subplots(figsize=(12,5))
    returning.set_index("order_month")[["new_revenue","returning_revenue"]].plot(kind="bar",stacked=True,ax=ax,color=["#5c92b6","#e59b54"])
    ax.set(title="Revenue by first-purchase month",xlabel="Purchase month",ylabel="Revenue (BRL)")
    ax.tick_params(axis="x",rotation=45)
    save_plot(fig,out,"customer_revenue")
    for col,title,cmap,file in [
        ("retention_rate","Customer cohort retention (%)","Blues","cohort_retention"),
        ("cohort_inactivity_rate","Customer cohort inactivity (%)","Oranges","cohort_inactivity"),
        ("revenue_retention_rate","Cohort revenue retention (%)","Greens","revenue_retention")]:
        matrix = cohorts.pivot(index="cohort_month",columns="month_number",values=col)
        fig, ax = plt.subplots(figsize=(max(9,min(18,matrix.shape[1]*.65+3)),max(5,min(16,matrix.shape[0]*.4+2))))
        sns.heatmap(matrix,mask=matrix.isna(),annot=True,fmt=".1f",cmap=cmap,ax=ax,
                    vmin=0,vmax=100 if col!="revenue_retention_rate" else None,annot_kws={"size":8})
        ax.set(title=title,xlabel="Months since first recorded purchase",ylabel="First-purchase cohort")
        save_plot(fig,out,file)
    timeseries(churn.rename(columns={"previous_month":"order_month"})[["order_month","inactivity_rate"]],
               "Next-month customer inactivity (not permanent churn)","Inactivity (%)","customer_inactivity")
    fig,ax = plt.subplots(figsize=(10,5))
    sns.histplot(values[values>0],bins=40,log_scale=True,ax=ax,color="#397e9a")
    ax.set(title=f"Positive order value distribution | zero values: {int((values==0).sum())}",xlabel="Payment per order (BRL, log scale)",ylabel="Orders")
    save_plot(fig,out,"order_distribution")
    fig,ax = plt.subplots(figsize=(12,5))
    ax.plot(a.order_month,a.revenue,marker="o",label="Actual")
    ax.plot(a.order_month,a.rolling_mean,linestyle="--",label="Prior 6-month mean")
    ax.fill_between(a.order_month,a.rolling_mean-2*a.rolling_std,a.rolling_mean+2*a.rolling_std,color="#5c92b6",alpha=.17,label="Mean ± 2 SD")
    ax.scatter(flagged.order_month,flagged.revenue,color="#bb3d37",s=85,label="Flagged",zorder=4)
    ax.set(title="Revenue anomaly screening",xlabel="Purchase month",ylabel="Revenue (BRL)")
    ax.tick_params(axis="x",rotation=45)
    ax.legend()
    save_plot(fig,out,"anomaly_detection")
    # Reconciliation and quality assertions
    checks = {
        "monthly revenue equals KPI revenue": np.isclose(monthly.revenue.sum(),k.revenue,rtol=0,atol=.01),
        "monthly order count equals KPI orders": monthly.orders.sum()==k.orders,
        "customer revenue split reconciles each month": np.allclose(returning.new_revenue+returning.returning_revenue,monthly.revenue,rtol=0,atol=.01),
        "repeat purchase rate within [0,100]": 0<=rep.repeat_rate<=100,
        "cohort customer retention within [0,100]": cohorts.retention_rate.between(0,100).all(),
        "cohort month zero is 100%": np.allclose(cohorts.loc[cohorts.month_number==0,"retention_rate"],100),
        "cohort retention and inactivity sum to 100": np.allclose(cohorts.retention_rate+cohorts.cohort_inactivity_rate,100),
        "monthly inactivity within [0,100]": churn.inactivity_rate.between(0,100).all(),
        "volume plus AOV effect reconciles where defined": np.allclose((a.volume_effect+a.aov_effect).dropna(),a.loc[(a.volume_effect+a.aov_effect).notna(),"revenue_change"],rtol=0,atol=.01),
        "unique month rows": monthly.order_month.is_unique,
    }
    pd.DataFrame([{"check":name,"passed":bool(ok)} for name,ok in checks.items()]).to_csv(out/"validation_checks.csv",index=False)
    failed = [n for n,ok in checks.items() if not ok]
    if failed:
        raise AssertionError(f"Validation failed: {failed}")
    print("All validation checks passed.",flush=True)
    return a, flagged, stats

# === Generate evidence-based executive summary and reproducible repository ===
def write_readme(root, results, flagged, start, end):
    k = results["01_business_kpis"].iloc[0]
    repeat = results["04_repeat_purchase"].iloc[0]
    monthly = results["02_monthly_revenue"]
    rev = results["05_new_returning_revenue"]
    cohorts = results["06_cohort_retention"]
    churn = results["07_monthly_inactivity"]
    category = results["03_category_performance"]
    audit = results["10_coverage_audit"].iloc[0]
    peak = monthly.loc[monthly.revenue.idxmax()]
    return_share = 100*rev.returning_revenue.sum()/k.revenue
    m1 = cohorts[cohorts.month_number==1]
    m1_rate = 100*m1.active_customers.sum()/m1.cohort_size.sum() if len(m1) else np.nan
    m1_text = f"{m1_rate:.2f}%" if np.isfinite(m1_rate) else "not observed"
    inactivity = 100*churn.inactive_customers.sum()/churn.active_customers.sum() if len(churn) else np.nan
    inactive_text = f"{inactivity:.2f}%" if np.isfinite(inactivity) else "not observed"
    top_text = f"{category.iloc[0].category} (BRL {category.iloc[0].merchandise_sales:,.2f})" if len(category) else "no valid item prices"
    anomaly_lines = []
    for row in flagged.itertuples():
        effect = "unavailable"
        if np.isfinite(row.volume_effect) and np.isfinite(row.aov_effect):
            effect = f"volume effect BRL {row.volume_effect:,.2f}; average order value effect BRL {row.aov_effect:,.2f}"
        anomaly_lines.append(f"- {row.order_month}: z={row.z_score:.2f}, revenue BRL {row.revenue:,.2f}; {effect}.")
    anomalies = "\n".join(anomaly_lines) or "- No months met the configured anomaly threshold."
    charts = [("Monthly revenue","monthly_revenue"),("Revenue growth","revenue_growth"),
              ("New and returning customer revenue","customer_revenue"),("Customer retention","cohort_retention"),
              ("Revenue retention","revenue_retention"),("Cohort inactivity","cohort_inactivity"),
              ("Monthly inactivity","customer_inactivity"),("Product category sales","top_categories"),
              ("Order value distribution","order_distribution"),("Anomaly diagnostics","anomaly_detection")]
    visualizations = "\n\n".join(f"### {title}\n![{title}](outputs/{file}.png)" for title,file in charts)
    readme = f"""# E-Commerce Revenue Retention & Customer Churn Analytics

**Author:** Diksha Goswami | BSc Economics and Finance, Ashoka University

## Executive summary

This end-to-end Business Intelligence pipeline combines six Olist relational tables in SQLite and produces reproducible SQL analyses and Python EDA. The analysis window is {start} through {end}, inclusive (purchase month). All amounts are Brazilian reais (BRL).

| KPI | Result |
|---|---:|
| Delivered-order payment revenue | BRL {k.revenue:,.2f} |
| Delivered orders | {int(k.orders):,} |
| Unique purchasing customers | {int(k.customers):,} |
| Average order value | BRL {k.average_order_value:,.2f} |
| Repeat purchase rate (within window) | {repeat.repeat_rate:.2f}% |
| Returning-customer revenue share | {return_share:.2f}% |
| Weighted month-1 cohort retention | {m1_text} |
| Weighted next-month inactivity | {inactive_text} |

**Key findings**

- Peak monthly payment revenue: {peak.order_month}, BRL {peak.revenue:,.2f}.
- Returning customers account for {return_share:.2f}% of delivered-order payment revenue; their first recorded purchase occurred in an earlier month.
- The observed repeat purchase rate is {repeat.repeat_rate:.2f}%; weighted first-follow-up-month retention is {m1_text}.
- Highest item-price merchandise sales category: {top_text}.
- Revenue anomaly screening flagged {len(flagged)} month(s), using absolute rolling z-scores above 2.

### Anomaly diagnostics

{anomalies}

These are statistical screening flags, not evidence of causal events. See the anomaly diagnostics CSV for order growth, AOV growth and additive revenue drivers. The category-drivers CSV gives the five largest absolute item-sales changes for each flagged month, on a separate merchandise-sales basis.

## Business recommendations

1. Test a second-purchase campaign in a randomized holdout experiment. Track month-1 retention (baseline {m1_text}), incremental purchases, contribution margin and discount cost.
2. Segment customers by time since recorded first purchase. Use the returning-revenue share ({return_share:.2f}%) as a baseline; compare reactivation outcomes against a control group.
3. Review inventory availability and supplier performance in leading categories, including {top_text}; monitor stockouts and margins before expanding supply.
4. Monitor monthly revenue, order volume and AOV. Investigate flagged months using the driver tables, demand records, promotions and operational data before acting. If no flags occur, continue monitoring.
5. Treat inactivity as a behaviour signal rather than confirmed permanent churn; track reactivation and test 60/90-day windows in future work.

## Dataset and modelling

Source: [Brazilian E-Commerce Public Dataset by Olist]({SOURCE}).

Tables: customers, orders, order items, order payments, products and category translation. Customers are identified across orders using customer_unique_id, not customer_id. Payments are aggregated to one row per order before joining to customers and delivered orders. Product category analysis uses item prices rather than incorrectly allocating an entire order payment to every item. SQLite materializes and indexes the order fact for efficient queries.

Coverage: {int(audit.delivered_raw_clean):,} delivered orders in deduplicated source orders; {int(audit.delivered_with_valid_customer_date_payment):,} have matching valid customer, date and payment; {int(audit.analyzed_orders):,} are in the analysis window. Exact duplicates are removed; duplicate/null primary keys cause a clear error. Missing or negative payment amounts exclude the entire order from the fact; invalid item prices are excluded from merchandise-sales calculations. See data and column quality CSVs.

## Metric definitions

| Metric | Definition |
|---|---|
| Revenue proxy | Sum of payments on delivered orders, aggregated to integer cents; includes freight if paid; not accounting revenue or profit. |
| Average order value | Revenue proxy divided by distinct delivered orders. |
| Repeat purchase rate | Unique customers with at least two eligible orders during window / customers during window. |
| New/returning revenue | Revenue in a customer's first observed eligible month / subsequent observed months. |
| Cohort retention | Customers who purchase in month t / customers in first recorded purchase month. |
| Cohort inactivity | 100% minus month-t cohort retention; customers may return later. |
| Cohort revenue retention | Cohort payment revenue in month t / its month-0 payment revenue. Can exceed 100%. |
| Next-month inactivity | Previous-month active customers with no eligible purchase in the following observed month / previous-month active customers. |
| Weighted retention | Sum of active month-1 customers / sum of cohort sizes for cohorts with month 1 observed. |
| Anomaly | Absolute z-score above 2 against up to six preceding months, minimum three, sample standard deviation. Zero variance gives no score. |
| Revenue driver bridge | Change in order count × previous AOV + current order count × change in AOV; equals revenue change where both AOVs exist. |

## Visualizations

{visualizations}

## Reproduce from a fresh environment

1. Clone/download the repository. Use Python 3.12 (recommended).
2. Download the Olist ZIP from Kaggle and extract its six required CSVs into the data folder (or pass the ZIP directly).
3. In a terminal at the repository root:

    python -m venv .venv

Activate: Windows PowerShell: `.venv\\Scripts\\
Activate.ps1`; macOS/Linux: `source .venv/bin/activate`.

    python -m pip install -r requirements.txt
    python analysis.py --data data --output . --start-month {start} --end-month {end}

Alternative: `python analysis.py --data archive.zip --output . --start-month {start} --end-month {end}`.

The script recreates the SQLite database, writes standalone SQL files and generates aggregate outputs, charts and this README. No credentials or API keys are required. The notebook is an optional Colab entry point. Raw order data and the local database are not published.

## Repository structure

- analysis.py: full reproducible pipeline
- requirements.txt: pinned direct Python dependencies
- sql/: ordered, readable SQL scripts; execute 00 after source tables are loaded, then remaining queries
- outputs/: aggregate CSVs, PNG charts, analysis diagnostics and validation results
- data/README.md: instructions to obtain the source data
- optional notebook: self-contained Colab workflow

## Limitations

The default window January 2017–July 2018 is a deliberately conservative analysis interval to avoid the sparse opening period and potentially incomplete late deliveries in the Olist extract; it is an analytical choice, not proof of full coverage. First-purchase dates use all eligible recorded history, but purchases prior to the extract may be unobserved. Cohorts include only first purchases within the selected window; unobserved future months are blank, while observed months with no purchases are zero. Customer inactivity is not permanent churn. Repeat rate varies with observation length; order-payment amount is not platform revenue or profitability. Anomaly baselines may be distorted by trend, seasonality or a short history. No causal claims are made. Python direct dependencies are pinned; transitive dependency versions are not locked.
"""
    (root/"README.md").write_text(readme,encoding="utf-8")
    (root/"requirements.txt").write_text(REQUIREMENTS,encoding="utf-8")
    (root/".gitignore").write_text("data/*\n!data/README.md\n*.db\n*.db-*\n*.zip\n.venv/\n__pycache__/\n.ipynb_checkpoints/\n.env\n",encoding="utf-8")
    (root/"data").mkdir(exist_ok=True)
    (root/"data/README.md").write_text(f"# Data setup\n\nDownload the Olist archive from {SOURCE}. Extract the CSVs here or use --data with the ZIP path. Required files:\n"+"\n".join(f"- {f}" for f in FILES.values())+"\nRaw data is not included.",encoding="utf-8")

def run_pipeline(data, root, start="2017-01", end="2018-07"):
    data, root = Path(data).expanduser().resolve(), Path(root).expanduser().resolve()
    if not data.exists():
        raise FileNotFoundError(f"Dataset not found: {data}")
    import re
    for month in [start,end]:
        if not re.fullmatch(r"\d{4}-(0[1-9]|1[0-2])",month):
            raise ValueError("Month format must be YYYY-MM.")
    if pd.Period(end,freq="M").ordinal-pd.Period(start,freq="M").ordinal<3:
        raise ValueError("Use at least four consecutive months.")
    for folder in ["data","sql","outputs"]:
        (root/folder).mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="olist-csv-") as tmp:
        if data.is_file():
            extract_required(data,Path(tmp))
            csv_dir = Path(tmp)
        else:
            csv_dir = data
        print("Auditing and loading CSVs...",flush=True)
        tables = load_data(csv_dir,root/"outputs")
        raw_months = tables["orders"]["order_purchase_timestamp"].dropna().str[:7]
        if raw_months.empty or start<raw_months.min() or end>raw_months.max():
            raise ValueError(f"Analysis window {start} to {end} outside observed source months {raw_months.min()} to {raw_months.max()}.")
        results = run_sql(tables,root,start,end)
    print("Creating charts and validating results...",flush=True)
    a,flags,stats = analyze(results,root/"outputs")
    write_readme(root,results,flags,start,end)
    write_companion_notebook(root,start,end)
    print("\nBUSINESS KPIs\n",results["01_business_kpis"].to_string(index=False))
    print("\nREPEAT PURCHASE\n",results["04_repeat_purchase"].to_string(index=False))
    print("\nANOMALY FLAGS\n",flags[["order_month","revenue","z_score","volume_effect","aov_effect"]].to_string(index=False))
    print(f"\nCompleted. Project written to {root}",flush=True)
    return results

def write_companion_notebook(root, start, end):
    """A documented interactive EDA entry point for the finished repository."""
    import json
    def md(source):
        return {"cell_type":"markdown","metadata":{},"source":source.splitlines(keepends=True)}
    def code(source):
        return {"cell_type":"code","metadata":{},"execution_count":None,"outputs":[],"source":source.splitlines(keepends=True)}
    cells = [
        md("# Olist capstone: interactive EDA\nDiksha Goswami | Business Intelligence and SQL\n\nThis notebook runs the reproducible pipeline in analysis.py and displays the aggregate results. Install requirements.txt first. Put the six CSVs in data/ or the Olist ZIP in the repository root."),
        code("from pathlib import Path\nimport sys\nimport pandas as pd\nfrom IPython.display import display, Image, Markdown\nROOT = Path.cwd()\nif not (ROOT/'analysis.py').exists(): ROOT = ROOT.parent\nsys.path.insert(0,str(ROOT))\nfrom analysis import run_pipeline\nDATA = ROOT/'archive.zip' if (ROOT/'archive.zip').exists() else ROOT/'data'"),
        md("## 1. Ingest, audit and query\nSix CSVs are collected into SQLite. The SQL fact aggregates payment rows before joining, and indexes prevent repeated slow joins. SQL outputs contain revenue, repeat purchasing, cohorts, inactivity and category metrics."),
        code(f"results = run_pipeline(DATA, ROOT, {start!r}, {end!r})"),
        md("## 2. Data quality and validation\nInspect null counts, duplicate handling, reconciliation and coverage before interpreting trends."),
        code("display(pd.read_csv(ROOT/'outputs/data_quality_report.csv'))\ndisplay(results['10_coverage_audit'])\ndisplay(pd.read_csv(ROOT/'outputs/validation_checks.csv'))"),
        md("## 3. Revenue and retention\nCohort inactivity is a proxy, not permanent churn. Observed zeros differ from future unobserved months. Revenue is delivered payment value, not accounting profit."),
        code("display(results['01_business_kpis'])\ndisplay(results['04_repeat_purchase'])\ndisplay(results['06_cohort_retention'].head(12))\nfor name in ['monthly_revenue','customer_revenue','cohort_retention','revenue_retention','cohort_inactivity','customer_inactivity']:\n    display(Image(filename=str(ROOT/'outputs'/f'{name}.png')))"),
        md("## 4. Anomaly diagnostics and business findings\nA past-only rolling z-score marks unusual revenue months. Inspect order volume, AOV and product category changes before suggesting explanations."),
        code("display(pd.read_csv(ROOT/'outputs/anomaly_diagnostics.csv'))\ndisplay(pd.read_csv(ROOT/'outputs/anomaly_category_drivers.csv'))\nfor name in ['anomaly_detection','top_categories','order_distribution']:\n    display(Image(filename=str(ROOT/'outputs'/f'{name}.png')))"),
        md("## 5. Executive summary\nThe automatically generated README contains actual computed metrics, charts, limitations and evidence-based recommendations."),
        code("display(Markdown((ROOT/'README.md').read_text(encoding='utf-8')))"),
    ]
    notebook = {"cells":cells,"metadata":{"kernelspec":{"display_name":"Python 3","language":"python","name":"python3"},"language_info":{"name":"python","version":"3.12"}},"nbformat":4,"nbformat_minor":4}
    (root/"notebooks").mkdir(exist_ok=True)
    (root/"notebooks/EDA_review.ipynb").write_text(json.dumps(notebook,indent=1),encoding="utf-8")

def package_repository(root, zip_path):
    """Package only intended public repository files; exclude raw CSVs and local DB."""
    root,zip_path = Path(root),Path(zip_path)
    entries = [root/p for p in ["README.md","requirements.txt",".gitignore","analysis.py","data/README.md"]]
    entries += sorted((root/"sql").glob("*.sql"))
    entries += sorted((root/"outputs").glob("*.png"))
    entries += sorted((root/"outputs").glob("*.csv"))
    if (root/"notebooks").exists():
        entries += sorted((root/"notebooks").glob("*.ipynb"))
    with zipfile.ZipFile(zip_path,"w",compression=zipfile.ZIP_DEFLATED) as z:
        for p in entries:
            if p.is_file():
                z.write(p,p.relative_to(root))
    return zip_path

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data",default="data",help="CSV directory or Olist ZIP")
    parser.add_argument("--output",default=".",help="Project directory")
    parser.add_argument("--start-month",default="2017-01")
    parser.add_argument("--end-month",default="2018-07")
    args=parser.parse_args()
    root=Path(args.output).resolve()
    run_pipeline(args.data,root,args.start_month,args.end_month)
    source=Path(__file__).resolve()
    if source!=root/"analysis.py":
        shutil.copyfile(source,root/"analysis.py")
    package_repository(root,root/"ecommerce-bi-analytics.zip")

if __name__=="__main__":
    main()
