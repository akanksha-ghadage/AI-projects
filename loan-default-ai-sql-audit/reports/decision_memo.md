# Where to pilot earlier credit-card outreach

**To** Credit risk manager  
**Scope** Historical Taiwan credit-card cohort. April–September 2005 history and next-month default.

## Decision

Test an outreach queue based on recent and repeated repayment delays. This dataset supports prioritizing what to test on current accounts. Use a current, time-separated validation cohort before relying on the score.

## What the cohort shows

6,636 of 30,000 accounts defaulted next month (22.12%). Among the 3,744 accounts with positive delay in at least three months, 2,246 defaulted (60.0%). Among 19,931 accounts with no positive delay, 2,334 defaulted (11.7%).

## Pilot design

- **Review repeated delays first.** Start with customers who show positive delay in at least three recent monthly observations. In the historical cohort this group held 33.8% of all defaults. Measure cure rate and contacts required against the current process.
- **Monitor the first sign of deterioration.** Of 2,369 accounts with no positive delay in April–August and a positive delay in September, 854 defaulted (36.0%). Test whether a reminder at the first positive delay helps this group.
- **Evaluate the score as a queue.** The top 750 of 7,500 holdout scores captured 466 of 1,659 defaults (28.1%). ROC AUC was 0.743. The top decile's 65.8% mean prediction was higher than its 62.1% observed rate. Check calibration and workload on current data before setting thresholds.

The history covers one card product in Taiwan. Segment gaps are descriptive and may reflect other variables. The holdout is random within one outcome month.

Data source is I-Cheng Yeh’s *Default of Credit Card Clients* from UCI. Data reshaped and aggregated under CC BY 4.0. [Dataset DOI](https://doi.org/10.24432/C55S3H)
