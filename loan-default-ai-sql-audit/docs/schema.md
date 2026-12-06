# From workbook to SQL

The official UCI workbook has one row per account. Six monthly columns each for bills, payments, and repayment status were reshaped into separate SQL relations. The outcome was isolated from predictors. Demographic columns are excluded from the SQL project.

```mermaid
erDiagram
    ACCOUNTS ||--|| OUTCOMES : account_id
    ACCOUNTS ||--o{ BILLS : account_id
    ACCOUNTS ||--o{ PAYMENTS : account_id
    ACCOUNTS ||--o{ POSITIVE_DELAYS : account_id
    BILLS ||--|| PAYMENTS : account_and_month
    BILLS ||--o| POSITIVE_DELAYS : account_and_month
```

## What one row means

- `raw.accounts` holds one known credit-card account and its credit limit. Key `account_id`. **30,000 rows.**
- `raw.outcomes` holds one next-month label for each account. Key `account_id`. **30,000 rows.**
- `raw.bills` holds one signed bill statement amount for one account and month. Key `(account_id, activity_month)`. **180,000 rows.**
- `raw.payments` holds one recorded amount paid for one account and month, including zero. Key `(account_id, activity_month)`. **180,000 rows.**
- `raw.positive_delays` holds one account-month with a recorded positive repayment-delay code. Key `(account_id, activity_month)`. **25,026 rows.**
- `analytics.account_month_activity` holds one matched bill, payment, and delay observation for one account-month. Key `(account_id, activity_month)`. **180,000 rows.**
- `analytics.account_features` holds one account with April–September measures and a separate October label. Key `account_id`. **30,000 rows.**
- `analytics.monthly_portfolio` holds additive totals and counts for a calendar month. Key `activity_month`. **6 rows.**

The app builds a separate database. `demo.portfolio` has one row for the full cohort, `demo.segments` one row per segment type and group, `demo.monthly_portfolio` one row per month, and `demo.limit_delay` one row per credit-limit and delayed-month band.

## Check the join as it happens

- Start with 30,000 accounts. Joining outcomes leaves **30,000 accounts**.
- Start with 180,000 bill observations. Join payments on both account and month and confirm **180,000 account-months**.
- Left join the positive delays on the same two keys and confirm **180,000 account-months**. Accounts without a positive code still contribute to the denominator.
- Roll the joined rows up by account and confirm **30,000 accounts**. Join the account-level history to static attributes and labels and confirm **30,000 accounts**.
- As a comparison, join bills to payments using only account ID. Each account then has 6 × 6 combinations, for **1,080,000 rows**.

The loader checks key uniqueness, non-null keys and unmatched account IDs. The dbt tests check monthly coverage per account, label validity, null handling, and reconciliation. [Audit of row counts](../reports/grain_checks.json)
