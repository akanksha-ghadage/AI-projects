# Power BI build kit

The files below are ready to import in Power BI Desktop on Windows. The working [Streamlit dashboard](../docs/risk_dashboard.png) shows the intended measures and layout.

1. In Power Query, create a text parameter named `DataFolder` and point it at this kit's `data` folder.
2. Create a blank query called `Bundle`. In Advanced Editor paste [Bundle.pq](Bundle.pq) and disable load for `Bundle`.
3. Create a blank query for each dimension and fact CSV, plus `ModelSummary`. Give each query the exact file stem. Paste `= Bundle[DimCreditLimit]` in the formula bar for `DimCreditLimit` and follow the same pattern for the others. Close and Apply.
4. Create the relationships shown below. Use a single filter direction from dimension to fact. Keep `ModelSummary` disconnected.
5. Add the measures from [measures.dax](measures.dax). Format rates as percentages, lift with two decimals, and AUC with three decimals. Sort band and decile labels by their numeric keys, month labels by `MonthID`, and segment labels by `SegmentOrder`. Import [theme.json](theme.json) from the report themes menu.

```mermaid
erDiagram
    DimCreditLimit ||--o{ FactCohort : LimitBandID
    DimDelay ||--o{ FactCohort : DelayBandID
    DimSegment ||--|| FactSegment : SegmentID
    DimMonth ||--|| FactMonthly : MonthID
    DimRiskDecile ||--|| FactRiskDecile : RiskDecileID
```

The three single-grain pairs on the right have unique keys on both sides in this extract. Power BI can import them as one-to-one with its required bidirectional filtering, or as one-to-many with the dimension on the one side and a single filter direction. Their tables are isolated from the other subject areas.

## Report pages

- **Portfolio.** Show cohort accounts, next-month default rate, and defaults captured in the highest holdout decile. Add a limit-by-delay matrix using cohort accounts and cohort default rate. Use a single-select `SegmentType` slicer on the segment chart.
- **Repayment history.** Plot monthly delay rate from April through September and use account-month count as the denominator. Display New Taiwan dollars for bills and payments. October is the single outcome month.
- **Risk model.** Compare holdout observed rate and mean score by decile. Show holdout ROC AUC, observed rate, and lift. Decile 1 is highest risk.

With all filters clear, cohort totals should be 30,000 accounts, 6,636 defaults, and a 22.12% default rate. The highest decile should show 466 defaults among 750 held-out accounts, accounting for 28.09% of all holdout defaults.

Each segment family describes the same population. The segment measure returns a blank when multiple families are in context to prevent double counting. Cohort, history, and score cards have separate filter contexts. The bundled exports are aggregate by design. When building an internal drill-through, import the locally generated `data/holdout_accounts.csv` from the project root separately and relate its decile to `DimRiskDecile`.

Rebuild the imports after rerunning the risk pipeline with `python -m src.export_power_bi` from the project root.

[Microsoft Power BI star-schema guide](https://learn.microsoft.com/en-us/power-bi/guidance/star-schema) · [Report themes](https://learn.microsoft.com/en-us/power-bi/create-reports/desktop-report-themes)
