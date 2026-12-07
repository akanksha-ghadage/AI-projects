# Raw table samples

The first 20 rows of each raw table, so you can see what one row means without running the loader. The full tables are rebuilt from the official UCI workbook by `python -m src.load` and are not committed.

| File | One row means | Full table rows |
|---|---|---|
| [raw_accounts_sample.csv](raw_accounts_sample.csv) | one account and its credit limit | 30,000 |
| [raw_outcomes_sample.csv](raw_outcomes_sample.csv) | one account's next-month default label | 30,000 |
| [raw_bills_sample.csv](raw_bills_sample.csv) | one account's bill in one month | 180,000 |
| [raw_payments_sample.csv](raw_payments_sample.csv) | one account's payment in one month, zeros included | 180,000 |
| [raw_positive_delays_sample.csv](raw_positive_delays_sample.csv) | one account-month with a positive delay code | 25,026 |

Bills and payments have six rows per account (April to September 2005), so 20 rows cover the first few accounts. The delay table only holds months with a recorded delay, so account 1 appears twice (August and September).

Source: I-Cheng Yeh (2009), *Default of Credit Card Clients*, UCI Machine Learning Repository, [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). Amounts are in New Taiwan dollars. [Schema and grain](../docs/schema.md)
