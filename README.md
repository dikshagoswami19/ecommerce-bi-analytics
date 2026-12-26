# E-Commerce Revenue Retention & Customer Churn Analytics

**Author:** Diksha Goswami | BSc Economics and Finance, Ashoka University

## Executive summary

This end-to-end Business Intelligence pipeline combines six Olist relational tables in SQLite and produces reproducible SQL analyses and Python EDA. The analysis window is 2017-01 through 2018-07, inclusive (purchase month). All amounts are Brazilian reais (BRL).

| KPI | Result |
|---|---:|
| Delivered-order payment revenue | BRL 14,390,461.16 |
| Delivered orders | 89,860 |
| Unique purchasing customers | 86,960 |
| Average order value | BRL 160.14 |
| Repeat purchase rate (within window) | 3.00% |
| Returning-customer revenue share | 1.80% |
| Weighted month-1 cohort retention | 0.48% |
| Weighted next-month inactivity | 99.48% |

**Key findings**

- Peak monthly payment revenue: 2017-11, BRL 1,153,528.05.
- Returning customers account for 1.80% of delivered-order payment revenue; their first recorded purchase occurred in an earlier month.
- The observed repeat purchase rate is 3.00%; weighted first-follow-up-month retention is 0.48%.
- Highest item-price merchandise sales category: health_beauty (BRL 1,110,166.49).
- Revenue anomaly screening flagged 2 month(s), using absolute rolling z-scores above 2.

### Anomaly diagnostics

- 2017-05: z=2.02, revenue BRL 567,066.73; volume effect BRL 211,008.93; average order value effect BRL -34,894.38.
- 2017-11: z=5.50, revenue BRL 1,153,528.05; volume effect BRL 471,517.49; average order value effect BRL -69,129.71.

These are statistical screening flags, not evidence of causal events. See the anomaly diagnostics CSV for order growth, AOV growth and additive revenue drivers. The category-drivers CSV gives the five largest absolute item-sales changes for each flagged month, on a separate merchandise-sales basis.

## Business recommendations

1. Test a second-purchase campaign in a randomized holdout experiment. Track month-1 retention (baseline 0.48%), incremental purchases, contribution margin and discount cost.
2. Segment customers by time since recorded first purchase. Use the returning-revenue share (1.80%) as a baseline; compare reactivation outcomes against a control group.
3. Review inventory availability and supplier performance in leading categories, including health_beauty (BRL 1,110,166.49); monitor stockouts and margins before expanding supply.
4. Monitor monthly revenue, order volume and AOV. Investigate flagged months using the driver tables, demand records, promotions and operational data before acting. If no flags occur, continue monitoring.
5. Treat inactivity as a behaviour signal rather than confirmed permanent churn; track reactivation and test 60/90-day windows in future work.

## Dataset and modelling

Source: [Brazilian E-Commerce Public Dataset by Olist](https://www.kaggle.com/datasets/olistbr/brazilian-ecommerce).

Tables: customers, orders, order items, order payments, products and category translation. Customers are identified across orders using customer_unique_id, not customer_id. Payments are aggregated to one row per order before joining to customers and delivered orders. Product category analysis uses item prices rather than incorrectly allocating an entire order payment to every item. SQLite materializes and indexes the order fact for efficient queries.

Coverage: 96,478 delivered orders in deduplicated source orders; 96,477 have matching valid customer, date and payment; 89,860 are in the analysis window. Exact duplicates are removed; duplicate/null primary keys cause a clear error. Missing or negative payment amounts exclude the entire order from the fact; invalid item prices are excluded from merchandise-sales calculations. See data and column quality CSVs.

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

### Monthly revenue
![Monthly revenue](outputs/monthly_revenue.png)

### Revenue growth
![Revenue growth](outputs/revenue_growth.png)

### New and returning customer revenue
![New and returning customer revenue](outputs/customer_revenue.png)

### Customer retention
![Customer retention](outputs/cohort_retention.png)

### Revenue retention
![Revenue retention](outputs/revenue_retention.png)

### Cohort inactivity
![Cohort inactivity](outputs/cohort_inactivity.png)

### Monthly inactivity
![Monthly inactivity](outputs/customer_inactivity.png)

### Product category sales
![Product category sales](outputs/top_categories.png)

### Order value distribution
![Order value distribution](outputs/order_distribution.png)

### Anomaly diagnostics
![Anomaly diagnostics](outputs/anomaly_detection.png)

## Reproduce from a fresh environment

1. Clone/download the repository. Use Python 3.12 (recommended).
2. Download the Olist ZIP from Kaggle and extract its six required CSVs into the data folder (or pass the ZIP directly).
3. In a terminal at the repository root:

    python -m venv .venv

Activate: Windows PowerShell: `.venv\Scripts\
Activate.ps1`; macOS/Linux: `source .venv/bin/activate`.

    python -m pip install -r requirements.txt
    python analysis.py --data data --output . --start-month 2017-01 --end-month 2018-07

Alternative: `python analysis.py --data archive.zip --output . --start-month 2017-01 --end-month 2018-07`.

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
