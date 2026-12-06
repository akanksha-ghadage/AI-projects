# Credit card default and AI SQL audit

**Question.** Which repayment patterns were associated with next-month default, and did documented SQL views help an AI answer business questions correctly?

**Answer.** In a historical cohort of 30,000 Taiwanese credit-card accounts, 22.12% defaulted the next month. The rate was **60.0%** for accounts with a positive delay in at least three months and **11.7%** for accounts with none. On the same 30 questions, one local Qwen model went from **8/30 correct (26.7%)** with the raw schema to **20/30 (66.7%)** with documented dbt views. Five answers still ran and returned wrong results after the change.

[Live Streamlit app](https://credit-risk-lab-akanksha.streamlit.app/) · [Decision memo](reports/decision_memo.pdf) · [Original dashboard screenshot](docs/risk_dashboard.png) · [Free-text AI example using a local model](docs/ask_live_sql.png) · [Audit report](audit/REPORT.md) · [Power BI kit](power_bi/README.md)

## What the analysis found

- **Repayment history.** September delay was associated with a 50.3% default rate (3,429 of 6,818), compared with 13.8% (3,207 of 23,182) without a positive September delay.
- **Credit limits.** The rate was 36.1% below NT$50,000 (1,555 of 4,311) and 15.1% at NT$200,000 or above (1,687 of 11,150). These are unadjusted comparisons.
- **Risk score.** Logistic regression reached 0.743 ROC AUC on 7,500 held-out accounts. Its highest-risk tenth contained 466 of 1,659 holdout defaults (28.1%, or 2.81× the base rate). Mean predicted risk was 65.8% in that decile and 62.1% defaulted.
- **Join audit.** Joining bills to payments by account ID produces 1,080,000 rows. Matching both account and month produces 180,000 rows. The audit compares executed results, so a query that returns a number can still fail.

## Run the dashboard

Use Python 3.12. The packaged aggregate tables and audit logs power the cohort filters, review queue, query builder and SQL comparisons.

```bash
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install -r app/requirements.txt
python -m streamlit run app/streamlit_app.py
```

Select a heatmap cell to filter the portfolio, drag the review-queue slider to compare coverage, or build a cohort query and download its results. The audit tab shows the two model runs question by question. Follow [local model setup](docs/run_and_deploy.md) to enable free-text AI questions.

## Rebuild the analysis

From the project directory and with the virtual environment active:

```bash
python -m pip install -r requirements.txt
python -m src.load
python -m src.risk
python -m src.export_power_bi
python -m pytest -q
```

The loader downloads the official workbook, loads DuckDB, runs the dbt views and 16 data tests, and records the row counts at each join. Use `python -m src.load --archive /path/to/uci-350.zip` if you already have the original archive. The [schema diagram and table grain](docs/schema.md), [metric definitions](docs/metrics.md), and [join checks](reports/grain_checks.json) show how the numbers are constructed.

The [question bank](audit/questions.json) contains the 30 reference SQL queries. [Answer key outputs](reports/audit/answer_key.json), [raw-schema run](reports/audit/raw.jsonl), [documented-view run](reports/audit/semantic.jsonl), and [failure explanations](audit/reviews.json) record how each question was scored. The [benchmark setup](docs/run_and_deploy.md) reproduces the two passes with the pinned model revision.

## Dataset

I-Cheng Yeh (2009), *Default of Credit Card Clients*, UCI Machine Learning Repository. Taiwan. Repayment records span April–September 2005 and the source labels the outcome as default in the following month. Amounts are in New Taiwan dollars. The workbook was reshaped into five SQL relations, and the web app uses aggregate tables derived from them. [UCI dataset and licence](https://archive.ics.uci.edu/dataset/350/default+of+credit+card+clients) · [DOI](https://doi.org/10.24432/C55S3H) · [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/)

Kaggle's Home Credit competition limits data use to competition purposes. This portfolio uses the openly licensed UCI dataset. It covers one card product and contains credit limits and six months of repayment history. Income, other products, and prior loans are outside its coverage. Conclusions describe this historical cohort. [Home Credit competition rules](https://www.kaggle.com/competitions/home-credit-default-risk/rules)
