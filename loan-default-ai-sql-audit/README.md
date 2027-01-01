# Credit Risk Lab

**Question.** Who should a bank call first, which repayment patterns preceded credit-card default, and could an AI answer the same business questions correctly in SQL?

**Answer.** With 750 calls for 7,500 customers the model had not seen, sorting by **risk × balance** reached **60%** of the money that went unpaid. Calling the riskiest customers first reached **26%**. Among 30,000 Taiwanese credit-card accounts, next-month default was **60.0%** for accounts with a recorded delay in at least three months and **11.7%** for accounts with none. On the same 30 SQL questions, one model went from **8/30 correct** with the raw tables to **20/30** with documented dbt views. Five queries still ran and returned wrong answers.

**[Open the live dashboard](https://credit-risk-lab-akanksha.streamlit.app/)** · [One-page decision memo](reports/decision_memo.pdf) · [SQL audit report](audit/REPORT.md)

[![Credit Risk Lab preview. Next-month default was 11.7% with no delayed months and 60.0% with three or more. The SQL audit went from 8 of 30 correct with the raw schema to 20 of 30 with documented views.](docs/portfolio-preview.png)](https://credit-risk-lab-akanksha.streamlit.app/)

## Explore the dashboard

- **Call list.** Choose how many calls a team can make and compare four ways to order them. Enter the cost of a call to see how many are worth making.
- **Portfolio.** Click a heatmap cell to filter by credit limit and delayed months. The account count, default rate, and gap versus the portfolio update together.
- **Risk review.** Move the slider to see how many defaults a review queue of that size captured on the held-out data.
- **Ask the data.** Build a cohort query, read the SQL, and download results as CSV. Saved questions and the query builder run without an API key. Free-text AI questions use an optional model endpoint. [Local model setup](docs/run_and_deploy.md)
- **SQL audit.** Filter questions by whether the documented views fixed the answer, failed again, or introduced a regression. Compare the SQL and output with the reference answer.

## What I checked

**The joins.** Bills and payments each contain one observation per account and month. Joining on account ID alone produces **1,080,000 rows**. Joining on account and month produces **180,000**. Six months of records explain the sixfold difference. [Schema and grain](docs/schema.md) · [Join checks](reports/grain_checks.json)

**The risk model.** Logistic regression reached **0.743 ROC AUC** on 7,500 held-out accounts. Reviewing the highest-scored 10% would have covered **466 of 1,659 defaults (28.1%)** in that holdout. The full cohort default rate was **22.12%**. This was a random holdout from one historical cohort, so it does not establish how the model would perform on newer accounts. [Metric definitions](docs/metrics.md) · [Decile results](reports/data/deciles.csv)

**The call list.** All four orders use only what was known in September. At 750 calls, risk × balance reached 60% of unpaid balance, against 49% for late customers sorted by balance, 47% for the biggest balances and 26% for the highest risk scores. The gap to the closest one was 7 to 15 points in a 95% bootstrap range, and risk × balance came first in 10 of 10 other random splits. It reaches fewer defaulters (355 against 466), but they owe more. The data has no record of calls, so this shows money reached, not money saved. The model does not use sex or age, but the list reached less of the unpaid balance for customers under 30 (52%) than for those aged 30 to 39 (66%). [Code](src/calls.py) · [Results](reports/data/calls.json) · [Group check](reports/data/call_groups.csv)

**The AI's answers.** I ran Qwen2.5-Coder-3B on the same 30 questions with the raw schema and with documented dbt views. The benchmark compares executed results. For example, a query divided delayed accounts by rows from the delay-only table and reported **100%** for every month. The documented view supplied the full denominator. [Questions and reference SQL](audit/questions.json) · [Answer key outputs](reports/audit/answer_key.json) · [Both runs and failure breakdown](audit/REPORT.md)

## Results against simple baselines

Same 750 calls, same 7,500 held-out customers. Each list uses only what was known in September 2005.

| Order of calls | Share of unpaid balance reached | Range in 10 other random splits |
|---|---|---|
| **Risk × balance** | **60%** | 57% to 63% |
| Late customers, biggest balance first | 49% | 49% to 53% |
| Biggest balance first | 47% | 42% to 47% |
| Riskiest first | 26% | 26% to 30% |

## Who benefits, and who could be harmed

- **Could benefit:** a small team that cannot call everyone, and customers with large unpaid balances who may be offered a payment plan sooner.
- **Could miss out:** customers with small debts. On the main test, nobody who owed less than NT$33,000 was on the 750-call list. This affects customers under 30 more.
- **Could be bothered for no reason:** 395 of the 750 customers on the list did not default. A call should offer help, not pressure.
- **Before real use:** a lender should test the list on its own recent customers, set aside some calls for small debts, and have a person check the list.

## Limitations and risks

- **Not lending or financial advice.** This is a learning project. It should not be used to refuse credit.
- **Money reached is not money saved.** Nobody was called in this data, so the value of a call is a number the user enters.
- **Old data from one place.** The accounts are from Taiwan in 2005, and the test customers come from the same period. A lender must test it on its own recent customers.
- **Uneven across age groups.** The list reached 52% of the unpaid balance for customers under 30 and 66% for those aged 30 to 39. Over 30 other random splits the gap averaged 11 points. About 10 of those come from younger customers owing smaller balances, because the list favours bigger ones. The model ranked risk about as well for both groups (0.76 and 0.74 AUC). Giving each age group the same share of calls cut the gap to about 5 points and cost 0.3 points of total reach, but it uses age to choose calls, so a lender must first check that it is allowed. [Code](src/age_gap.py) · [Results](reports/data/age_gap.json)
- **AI-written SQL can be wrong without an error.** Five of 30 queries ran and still gave wrong answers, even with documented views. Check the SQL before trusting a number.

## Run it locally

From this project directory, use Python 3.12.

```bash
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install -r app/requirements.txt
python -m streamlit run app/streamlit_app.py
```

On Windows, use `py -3.12 -m venv .venv` and `.venv\Scripts\activate` for the first two lines.

<details>
<summary>Rebuild the DuckDB analysis and run the checks</summary>

```bash
python -m pip install -r requirements.txt
python -m src.load
python -m src.risk
python -m src.calls
python -m src.age_gap
python -m src.export_power_bi
python -m pytest -q
```

The loader downloads the official workbook and verifies table grain with 16 dbt tests. Use `python -m src.load --archive /path/to/uci-350.zip` to provide a local copy. [Reproduce the SQL audit](docs/run_and_deploy.md) · [Power BI import kit](power_bi/README.md)

</details>

## Data source

I-Cheng Yeh (2009), *Default of Credit Card Clients*, UCI Machine Learning Repository. The analysis uses April–September 2005 repayment history and next-month default. Amounts are in New Taiwan dollars. The workbook was reshaped into five tables, and the public query tool uses derived aggregates. [Sample rows from each table](samples/README.md) [Dataset and licence](https://archive.ics.uci.edu/dataset/350/default+of+credit+card+clients) · [DOI](https://doi.org/10.24432/C55S3H) · [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/)
