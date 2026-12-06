# Metric definitions

## Outcomes and repayment history

- **Next-month default rate** is the number of accounts with `default_next_month = 1` divided by accounts with a 0 or 1 label. Each account contributes once. The next month is October 2005 given the source's September cutoff. When combining credit-limit or delay groups, sum defaults and accounts first, then divide.
- **Positive delay flag** is true when the workbook's code is greater than zero. A code of 1 through 8 denotes that many months of delay and 9 denotes nine months or more in UCI's dictionary. The supplied workbook contains no 9 values. Values `-2`, `-1`, and `0` are grouped as no recorded positive delay. The UCI description does not give a complete interpretation of all non-positive codes.
- **Delayed months per account** counts calendar months with a positive flag from April through September. One month with code 3 adds one to the count and three to the maximum recorded severity. A flag represents a monthly status observation, so a continuing delinquency can appear in consecutive months.
- **Monthly delay share** divides account-months with a positive delay by all account-months that month. The sparse delay table supplies the numerator. The full monthly observation view supplies the denominator.
- **Credit-limit bands** are below NT$50,000, NT$50,000 to under NT$100,000, NT$100,000 to under NT$200,000, and NT$200,000 and above. They are credit-limit bands with no income interpretation.

## Amounts and holdout

- **Bills and payments.** All amounts are in New Taiwan dollars. Bills are signed. Zero payments remain in sums and denominators. A positive-bill mean divides signed-positive bill totals by the count of strictly positive bills. A same-month ratio of aggregate payments to bills does not show whether a given bill was paid in full.
- **Logistic regression.** Features come from credit limit and April–September accounts, bills, payments and status. The label, account ID and demographics are excluded from the feature matrix. Standardization and training use 22,500 accounts. The stratified 7,500-account holdout is used only for evaluation with seed 42.
- **Risk deciles.** Rank holdout scores high to low, break score ties by account ID and divide the list into ten groups of 750. Lift is each group's observed default rate divided by the 22.12% holdout rate. Capture is the share of holdout defaults in that group or in higher-ranked groups for the cumulative measure.
- **Calibration.** Compare mean predicted probability with observed rate in each holdout score decile. Brier score is the mean squared error of the probabilities. The baseline uses the train-set default share as a constant prediction for every holdout record.
