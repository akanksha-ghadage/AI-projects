# Data analytics projects

[![Credit Pulse India app showing bank credit of Rs 231.8 lakh crore, up 19.5% year on year](credit-pulse-india/docs/app-preview.png)](https://credit-pulse-india.streamlit.app/)

*Credit Pulse India: a live app on RBI data. Click the picture to open it.*

| Project | Question | Tools |
|---|---|---|
| [Credit Pulse India](credit-pulse-india/) | Where is Indian bank credit growing, and can an AI analyst answer questions about it safely? Credit grew 19.5% in the year to October 2026, led by NBFC lending (+33%) and gold loans (+73%). Text-to-SQL with a read-only guard, refusals and a 30-question accuracy test (28/30, then 30/30 after a prompt fix), a Gemini vs Groq comparison (Groq 28/30 but 3x faster), answers from RBI circulars that cite the PDF page, bad loans by sector read from RBI chart bars, a daily rupee anomaly alert, and a weekly AI brief where code drops any bullet with an unchecked number, both run by GitHub Actions, plus a PySpark + Delta lakehouse (bronze/silver/gold, Fabric-ready, tested against DuckDB) and a Power BI project (star schema, 19 DAX measures, 3 pages) kept as text in git. | RBI data, DuckDB, PySpark, Delta Lake, Python, Power BI (DAX), Gemini, Groq, RAG, Streamlit ([live app](https://credit-pulse-india.streamlit.app/)) |
| [Credit Risk Lab](loan-default-ai-sql-audit/) | Which repayment patterns preceded default, and can AI get the SQL right? Default was 60.0% with three or more delayed months versus 11.7% with none. The SQL audit went from 8/30 to 20/30 correct. | DuckDB, dbt, Python, Streamlit ([live app](https://credit-risk-lab-akanksha.streamlit.app/)) |
| [A/B test case study + calculator](https://github.com/akanksha-ghadage/ab-test-calculator) (now in its own repository) | Should a mobile game move its first gate from level 30 to 40? (No: −0.8 pp 7-day retention, and the test had a sample ratio mismatch I traced to its source) | Python, pandas, SciPy, statsmodels, Streamlit ([live app](https://ab-test-sample-size-calculator.streamlit.app/)), pytest |
| [Operations control tower](ops-control-tower/) | Are orders shipping on the day promised? (No: 57% were late, because the promise for each shipping mode is wrong. Fixing it would cut lateness to about 16% on this data.) SQL model with data checks, a daily overdue-order check run by GitHub Actions, an Excel MIS with Power Query and VBA, and a Power BI project. The public dataset looks rule-generated, so treat it as a method demo. | DuckDB, SQL, Python, Excel (Power Query, VBA), Power BI (DAX) |

## Licence

Code is under the [MIT licence](LICENSE). The source data keeps its own licence.
