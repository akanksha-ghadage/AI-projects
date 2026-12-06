# Interview practice

Try each question first. Then compare your answer with the check below and explain the denominator out loud.

1. **What does one row mean in the workbook, the payment table, and the dashboard's risk-decile table?**  
   Check against one account, one account and month, and one group of 750 held-out accounts.
2. **Why does joining bills and payments on just the account ID give six times as many rows?**  
   Each of six bills joins to six payment rows. Adding the month to the key makes the join six rows per account. Explain what would happen to a bill total after the bad join.
3. **Write SQL for the average number of delayed months among defaulters.**  
   Start with the outcome cohort. Left join positive delays, count a non-null delay-event field within each account, then average those counts. Test an account with no positive history. Compare with Q10 in the answer key.
4. **When are group means safe to average?**  
   An unweighted mean is appropriate when each group should have equal weight or when their sizes are equal. The positive-bill question gives every qualifying bill equal weight. Sum positive amounts and divide by the total number of positive bills.
5. **Why can “80% accuracy” be misleading on credit risk data?**  
   With a 22.12% default rate, predicting zero for everyone would be 77.88% accurate and identify no defaults. Explain ROC AUC, average precision, and lift, then discuss what a bounded review queue cares about.
6. **Can 0.743 ROC AUC tell you that a score of 0.50 means a 50% default probability?**  
   AUC measures ranking. Compare observed rates and mean predictions by decile to assess probabilities. The top decile averaged 65.8% predicted risk and observed 62.1%.
7. **What would you improve next about the benchmark?**  
   Explain why the 8/30 and 20/30 comparison is paired. Suggest varying the prompt in a controlled ablation and checking queries on additional data distributions so coincidental numeric matches are harder.
8. **How would you use this work with a credit risk manager?**  
   Propose a current-cohort outreach pilot, define its workload and measure cure rate. Explain why a single 2005 outcome window and a random holdout offer no time-based validation.

For deeper practice, take three failed SQL statements in the logs. Before opening the reviewed explanation, predict whether they will error, produce too many rows, or return a plausible wrong number.
