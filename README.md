# Data analytics projects

| Project | Question | Tools |
|---|---|---|
| [Credit Pulse India](credit-pulse-india/) | Where is Indian bank credit growing, and can an AI analyst answer questions about it safely? Credit grew 19.5% in the year to October 2026, led by NBFC lending (+33%) and gold loans (+73%). Text-to-SQL with a read-only guard, refusals and a 30-question accuracy test (28/30, then 30/30 after a prompt fix), a Gemini vs Groq comparison (Groq 28/30 but 3x faster), answers from RBI circulars that cite the PDF page, and a daily rupee anomaly alert run by GitHub Actions. | RBI data, DuckDB, Python, Gemini, Groq, RAG, Streamlit ([live app](https://credit-pulse-india.streamlit.app/)) |
| [Credit Risk Lab](loan-default-ai-sql-audit/) | Which repayment patterns preceded default, and can AI get the SQL right? Default was 60.0% with three or more delayed months versus 11.7% with none. The SQL audit went from 8/30 to 20/30 correct. | DuckDB, dbt, Python, Streamlit ([live app](https://credit-risk-lab-akanksha.streamlit.app/)) |
| [A/B test case study + calculator](ab-test-cookie-cats/) | Should a mobile game move its first gate from level 30 to 40? (No: −0.8 pp 7-day retention, and the test had a sample ratio mismatch I traced to its source) | Python, pandas, SciPy, statsmodels, Streamlit ([live app](https://ab-test-sample-size-calculator.streamlit.app/)), pytest |
