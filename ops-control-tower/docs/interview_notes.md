# Explaining this project in an interview

**30 seconds:** "I built a control tower for late orders. 57% of orders were late. I ruled out region,
segment and payment type, and found the delivery promise was set wrong for every shipping mode.
Changing the promise would cut lateness to about 16% on this data. I also flagged that the data looks
rule-generated, so I present it as a method, not as a real company's result."

| They may ask | Answer |
|---|---|
| Why DuckDB and SQL? | One file to run, and the same SQL moves to a warehouse with small changes. |
| What is the grain of each table? | `fact_orders` is one row per order, `fact_order_lines` one row per line. Lateness is counted on orders, so a five-line order is not counted five times. |
| How did you handle cancelled orders? | They are neither on time nor late, and are left out of both sides of the rate. |
| How do you know the numbers are right? | Nine checks stop the build, for example line totals equal order totals, and the source's late flag matches the rebuilt one. |
| What surprised you? | Orders after 1 October 2017 change shape: one line each and different products. I left them out of trends. |
| What would you not claim? | Stock-outs (no stock data), lost sales from a longer promise (not measurable), and anything about a real company. |
| Why not a machine learning model? | Shipping mode already explains most lateness. A model would add complexity without changing the action. |
| What would you do next with real data? | Split shipping time into picking, dispatch and transit to see which step is slow. |
