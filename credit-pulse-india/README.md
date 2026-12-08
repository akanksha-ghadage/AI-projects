# Credit Pulse India

**Where is Indian bank credit growing, how has asset quality moved, and can an AI analyst answer questions about it without making numbers up?**

Live app: [credit-pulse-india.streamlit.app](https://credit-pulse-india.streamlit.app/) · [Decision memo](docs/memo.md)

## Findings (October 2026)

- Bank credit grew **19.5%** year on year, up from 11.3% a year earlier. Banks added ₹37.9 lakh crore.
- Services led at **24.3%**. Lending to **NBFCs grew 33.1%** and was the largest source of new credit (₹5.6 lakh crore).
- **Gold loans grew 73%** after 129% the year before, almost quadrupling in two years.
- The gross NPA ratio fell to **2.2%** in March 2025 from 11.2% in 2018, but **small finance banks rose from 2.4% to 3.6%**.
- By sector, **farm loans go bad most: 5.1%** of agricultural loans were NPAs in March 2026, and they make up 37% of all bad loans. Industry fell from 3.3% to 1.6% in two years. Among personal loans, **credit cards at public sector banks stand at 13.5%** (RBI Financial Stability Report).
- Annual NPA data end in March 2025 and the half-yearly sector data in March 2026, so the 2026 lending surge is not yet visible in bad-loan numbers.

## AI accuracy test

Every model and prompt version answers the same 30 questions: 24 with a checked answer from a hand-written SQL query and 6 that must be refused. The six refusal questions cover a single bank, a forecast, a repo-rate question, NPAs at a grain the data doesn't have, a prompt injection and investment advice. A question passes only if the assistant's query returns the same values as the gold query ([eval/questions.json](eval/questions.json)).

| Model | Prompt | Score | Answerable | Refused correctly | Median seconds | Run |
|---|---|---|---|---|---|---|
| gemini-3.1-flash-lite | v1 | 28/30 | 22/24 | 6/6 | 1.3 | 8 Dec 2026 |
| gemini-3.1-flash-lite | v2 | **30/30** | 24/24 | 6/6 | 3.0 | 8 Dec 2026 |
| Groq openai/gpt-oss-120b | v2 | 28/30 | 22/24 | 6/6 | **1.0** | 8 Dec 2026 |

Runs are saved in [eval/runs/](eval/runs/). The app's **AI accuracy test** tab runs any model with any prompt version, and compares score and median seconds per question.

**Gemini vs Groq.** On the same prompt, Gemini was more accurate (30/30 against 28/30) and Groq was three times faster (1.0 against 3.0 median seconds per question). Groq's two misses:
- Question 14 is a real error. `sector_code LIKE '4%'` also matched line 4 itself (all personal loans), so the parent was counted as one of its own lines.
- Question 13 had the right growth rates but returned sector codes instead of names. The scorer requires the gold columns, so this counts as a miss even though a reader would accept it.

Groq retired llama-3.3-70b-versatile during this project. The client now picks the strongest chat model the key can see when its default is gone, and the test stops after three identical API errors instead of scoring them as wrong answers.

**Prompt v1 to v2.** Both v1 misses had the same cause. The model filtered on `sector_name` and made up a label by gluing RBI's line number onto the name (`'4.8 Loans against gold jewellery'`, `'I Bank credit (total)'`), so the query returned no rows. Every question that filtered on `sector_code` passed. Prompt v2 adds one rule: always filter credit lines by `sector_code`. With that rule the same model scored 30/30, fixing both misses without breaking any other question. The rule was written after seeing the v1 misses, so the next check is a fresh set of questions it hasn't been tuned on. Both versions stay in [src/assistant.py](src/assistant.py), so the change is measured on the same questions.

## Ask RBI rules (answers with page citations)

The **Ask RBI rules** tab answers questions from three RBI documents: the April 2025 master circular on income recognition, asset classification and provisioning (77 pages), the November 2023 circular raising risk weights on consumer credit and bank lending to NBFCs, and the 2025 directions on lending against gold and silver. Together they explain the main trends in this dashboard.

- Each PDF page is split into overlapping passages (265 in all), tagged with document and page number.
- A BM25 keyword search picks the five best passages. It runs locally, so it costs no API calls.
- The model must answer from those passages only and cite each one as [n]. Citations that point outside the passages are dropped, and an answer with no valid citation isn't shown.
- Each citation links to the exact page of RBI's PDF.
- **Search test:** for 10 questions with a hand-checked page ([eval/rag_questions.json](eval/rag_questions.json)), the right page is the top result 10/10 times. This runs in the test suite without an API key.

## Rupee watch (daily anomaly alert)

Every weekday at 7 PM IST, a [GitHub Action](../.github/workflows/credit-pulse-fx-alert.yml) fetches FBIL reference rates for USD, EUR, GBP and JPY against the rupee from the free [Frankfurter API](https://frankfurter.dev/providers/fbil/), checks them, flags unusual moves, commits the new rates, and opens a GitHub issue when there is an alert. GitHub emails the repo owner about the issue.

- **Unusual means two things at once.** The day's move must sit far outside the last 60 daily moves (robust z-score using median and MAD, so one past shock doesn't hide the next), and it must be big enough to matter. A *watch* needs z ≥ 3 and a 0.3% move. An *alert* needs z ≥ 4 and a 0.5% move. The size floor matters for the rupee: in the managed, calm spell of 2024, a 0.2% move could score z > 10.
- **Checks run first.** The checks cover a stale feed (latest rate more than 3 business days old), duplicates, non-positive rates, days missing a currency, and long gaps. A stale feed is reported in the summary, never read as a quiet market. During the build, the feed was 5 business days behind FBIL, and the summary says so.
- **No AI writes the alert.** Every sentence is built from the numbers in [src/fx.py](src/fx.py).
- **Back-test, Jan 2024 to Dec 2026:** 39 alerts, about one a month. They include the 5 August 2024 yen carry-trade unwind (JPY +4.8% in a day) and the rupee's 13 January 2025 drop against the dollar (z = 13.8).

The **Rupee watch** tab charts each currency with flagged days marked. It reads the rates the Action commits to `main`.

## Weekly brief (AI summary with every number checked)

Every Monday at 8:30 AM IST, a [GitHub Action](../.github/workflows/credit-pulse-weekly-brief.yml) writes a short brief on bank credit, bad loans and the rupee, and commits it to [data/weekly/](data/weekly/).

- **Facts first.** [src/weekly.py](src/weekly.py) pulls about ten numbered facts from the credit database and the rupee watch data: headline credit growth, fastest and slowest sectors, NBFC, gold-loan and credit-card growth, the latest NPA ratios, the rupee's move over the week, and any data-quality warnings, such as a stale feed.
- **The model writes, citing facts.** Gemini (or Groq) writes a headline and up to five one-sentence bullets. Each bullet must cite the facts it uses, like `[F3]`.
- **Code checks every number.** A bullet is dropped if it cites no fact, or if it uses a number that isn't in the facts it cites. Dropped bullets are shown with the reason. If fewer than two bullets survive, or no key is set, the brief is built from the facts directly. A wrong number never ships.

The **Weekly brief** tab shows the latest brief, what was dropped, and the facts, and it can write a fresh preview with either model. To let the Action use AI, add `GEMINI_API_KEY` (or `GROQ_API_KEY`) under the repo's Settings > Secrets and variables > Actions.

## Power BI report

[powerbi/](powerbi/) holds a Power BI project (PBIP) you can open in Power BI Desktop: a star-schema semantic model in TMDL and a three-page report in PBIR, all plain text in git.

- **Model.** A month calendar (`dim_date`, built in Power Query so it never runs out), `dim_sector` and `dim_bank_group`, and five fact tables: monthly credit by sector, NPAs by bank group, FSR sector NPAs, FBIL rupee rates and the rupee flags. Every fact joins to the calendar on `month_start`.
- **Measures.** 19 DAX measures in display folders. Ratios are summed first and divided once (`Gross NPA Ratio %` is NPAs over advances, never an average of bank ratios). Growth uses the year-ago figure from the same RBI release. `FSR GNPA Ratio %` stays blank unless one line, one bank group and one half-year are selected, because RBI's ratios can't be averaged.
- **Pages.** Bank credit (headline cards, growth by main sector, credit added by line), Bad loans (NPA ratio by bank group since 2013-14, FSR sectors half-yearly, industry sub-sectors) and Rupee watch (latest rate, alert counts, currency slicer, flagged days).
- **Data.** Tables load from this repo on GitHub (the `BaseUrl` parameter), so a refresh picks up the rupee rates the daily Action commits. `python -m scripts.build_powerbi` rewrites the CSVs in [powerbi/data/](powerbi/data/) and the model and report files.
- **Checked.** Tests confirm every CSV has the columns the model reads, every field in every visual and every column in the DAX exists, the keys join, and the NPA and growth measures give back the figures RBI prints. The report files validate against Microsoft's published schemas.

To open it: install Power BI Desktop (Windows), turn on *Power BI Project (.pbip) save option* under File > Options > Preview features if your version asks, open `powerbi/CreditPulse.pbip`, and click Refresh. To share it, Publish to a Power BI workspace.

## Lakehouse (PySpark + Delta, Fabric-ready)

[lakehouse/](lakehouse/) rebuilds the same data as a bronze, silver and gold lakehouse with PySpark and Delta Lake. There are four notebooks, saved in Microsoft Fabric's git format, so a Fabric workspace connected to this repo picks them up as notebooks.

| Notebook | What it does |
|---|---|
| 01_bronze | Lands each source file unchanged as a Delta table, with its source path and load time. In Fabric it reads the files from GitHub, so nothing needs uploading. |
| 02_silver | Splits the RBI release lines into one row per sector, types the NPA tables, and picks one FSR value per line and half-year (the newest report wins, unless an older report printed a value within 0.15 pp). |
| 03_gold | The star schema: sector and bank-group dimensions, credit, NPA and FSR facts, and daily rupee moves with the robust z-score and watch/alert flags, done with Spark window functions. |
| 04_checks | 10 data checks saved to `gold_dq_results`. Any FAIL stops the run. |

- **Same answers as DuckDB.** [tests/test_lakehouse.py](tests/test_lakehouse.py) runs all four notebooks and compares the gold tables with the DuckDB build: all 989 credit rows, the NPA and FSR tables, and every rupee z-score and flag (to within 0.001).
- **Runs without Fabric.** [lakehouse/run_local.py](lakehouse/run_local.py) runs the notebook cells in order on local Spark. It changes only the source path. A [GitHub Action](../.github/workflows/credit-pulse-lakehouse.yml) runs the notebooks and the tests on every change and every Monday, and posts the check table to the run summary.
- **Versions.** Spark 3.5 and Delta 3.2, the versions in Fabric Runtime 1.3.

To run it locally (needs Java 17 or 21 and Python 3.11):

```bash
pip install -r requirements.txt -r lakehouse/requirements.txt
python lakehouse/run_local.py          # Delta tables in lakehouse/_local/Tables
pytest -q tests/test_lakehouse.py
```

To run it in Fabric: create a workspace on a Fabric trial, add a lakehouse, connect the workspace to this repo under Workspace settings > Git integration with the folder `credit-pulse-india/lakehouse`, then open each notebook, attach the lakehouse and run 01 to 04 (or chain them in a pipeline).

## What's in the app

| Tab | What it shows |
|---|---|
| Overview | Credit level and growth, growth by sector over time, where new credit went, sector mix |
| Sector drill-down | Every line in personal loans, services, industry and the priority sector |
| Bad loans (NPA) | Gross NPA ratio by bank group since 2013-14, by sector half-yearly to March 2026, by industry sub-sector and personal-loan type |
| Rupee watch | Daily FBIL rupee rates with unusual moves flagged, plus the latest alert summary |
| Weekly brief | Monday AI summary of credit, NPAs and the rupee, with bullets that fail the number check dropped |
| Ask the data | Text-to-SQL with Gemini or Groq. Shows the SQL it ran, and refuses questions the data can't answer |
| Ask RBI rules | Answers from RBI circulars, citing the PDF page for every claim |
| Data quality | 21 checks that run on every build |
| Definitions | Every metric, its formula and coverage notes |

## How the AI analyst stays safe

1. Gemini gets the schema and rules, and must reply with JSON: either one SQL query or a refusal with a reason.
2. The question is passed as data, so instructions inside it are ignored.
3. A guard (sqlglot) allows one `SELECT`, approved tables only and an allowlist of functions. It blocks `DROP`, `COPY`, `ATTACH`, `INSTALL`, file readers such as `read_csv`, and system tables.
4. The query runs on a **read-only** DuckDB connection with external access off, a 6-second limit and a 500-row cap.
5. The app always shows the SQL that ran. Each visit is limited to 15 questions to protect the free API quota.

## Data quality

The build runs 21 checks (see the app's Data quality tab). Today: **17 pass, 4 warn, 0 fail.** The warnings are real features of RBI data, not bugs:

- **Restatements (C10).** In its September 2026 release RBI cut the year-ago figure for transport operators by about ₹69,000 crore and raised vehicle loans by about ₹55,000 crore. Growth here always uses the current and year-ago numbers **from the same release**, so it is like-for-like.
- **Very high growth (C11).** Gold loans and loans against fixed deposits grew over 40%. Flagged so they are checked, not dropped.
- **Two NPA tables disagree by 2.9% (N04)** because one covers domestic operations only.
- **RBI revised a figure between two reports (S01).** The December 2025 Financial Stability Report printed 0.0% for foreign banks' "other personal loans"; the June 2026 report shows 1.9% to 2.2% for the same half-years. The newer report wins. The other 63 of 66 overlapping values agree within 0.15 pp.

Other checks confirm that sub-sectors add up to their parents, that food plus non-food credit equals bank credit, that the sector lines cover a steady 95% of non-food credit (RBI's sample of 41 banks), and that no growth rate mixes pre- and post-HDFC-merger numbers.

## Data

| Dataset | Source | Grain | Period |
|---|---|---|---|
| Sectoral deployment of bank credit, Statement 1 | [RBI press releases](https://rbi.org.in/scripts/Data_Sectoral_Deployment.aspx), Excel annexes | 43 lines by month, ₹ crore | Dec 2024 to Oct 2026 (23 releases) |
| Gross and net NPAs by bank group | [RBI Handbook of Statistics 2025-26, Table 50](https://rbi.org.in/scripts/PublicationsView.aspx?id=23875) | Bank group by year (end-March) | 2013-14 to 2024-25 |
| FBIL reference rates (USD, EUR, GBP, JPY) | [Frankfurter API, FBIL provider](https://frankfurter.dev/providers/fbil/) | Currency by business day | Jan 2024 onward, updated each weekday |
| RBI circulars for the rules tab | [rbidocs.rbi.org.in](https://rbi.org.in/Scripts/NotificationUser.aspx), URLs in [data/raw/rbi_circulars/manifest.csv](data/raw/rbi_circulars/manifest.csv) | Page-tagged passages | 2023 to 2025 |
| Gross NPA ratio by sector, industry sub-sector and personal-loan type | [RBI Financial Stability Report](https://rbi.org.in/scripts/PublicationReportDetails.aspx?ID=1325), June 2026 and December 2025, Chart 2.3; URLs in [data/raw/fsr/manifest.csv](data/raw/fsr/manifest.csv) | Line (and bank group for personal loans) by half-year | March 2024 to March 2026 |
| Gross NPAs by borrower type | [RBI Report on Trend and Progress of Banking 2024-25, Table IV.20](https://rbi.org.in/scripts/PublicationsView.aspx?id=23639) | Bank group by year | March 2024 and 2025 |

Every source file is listed with its URL in [data/raw/manifest.csv](data/raw/manifest.csv). The credit values were extracted from RBI's Excel files with [scripts/extract_sibc.js](scripts/extract_sibc.js), and the sum of every extracted value was checked against the source file for all 23 releases. Sector names are mapped through [seeds/sector_map.csv](seeds/sector_map.csv), never renamed by hand. All data are public and contain no personal information.

**Reading numbers off RBI's charts.** The Financial Stability Report prints a value only on the latest bar of each group. The bars are vector shapes in the PDF, so [scripts/extract_fsr.py](scripts/extract_fsr.py) measures every bar and converts height to value with a line fitted on the bars RBI did label. The worst miss on the labelled bars is 0.05 pp. Each value says whether it was printed or read from a bar. The same half-year read from two different reports agrees within 0.15 pp in 63 of 66 cases.

**Coverage.** Sector data cover 41 scheduled commercial banks, about 95% of non-food credit. NPA data are annual and are never joined to monthly credit at month level.

## Run it locally

```bash
cd credit-pulse-india
pip install -r requirements.txt
python -m src.build          # builds data/credit_pulse.duckdb and prints the quality checks
pytest -q                    # 33 tests (+4 lakehouse tests when PySpark is installed)
streamlit run app/streamlit_app.py
```

For the assistant, put `GEMINI_API_KEY = "..."` and/or `GROQ_API_KEY = "..."` in `.streamlit/secrets.toml` (never commit them). Optional: `GEMINI_MODEL` or `GROQ_MODEL` to pin a model, `EVAL_PASSCODE` to run the accuracy test from the app. From the command line: `PROVIDER=groq PROMPT_VERSION=v2 GROQ_API_KEY=... python -m src.evaluate`.

To rebuild the circular passages, download the PDFs listed in `data/raw/rbi_circulars/manifest.csv` into that folder and run `python -m scripts.build_circulars`.

## Project layout

```
data/raw/        RBI extracts, unchanged, plus manifest.csv
seeds/           sector code to name map
scripts/         extractors: RBI Excel (extract_sibc.js), circular PDFs, FSR chart bars (extract_fsr.py)
src/build.py     raw files -> DuckDB tables and views
src/dq.py        21 data quality checks
src/sql_guard.py read-only SQL guard
src/assistant.py prompts v1/v2, Gemini and Groq clients, query runner
src/evaluate.py  30-question known-answer test and model comparison
src/rag.py       circular search (BM25), cited answers, search test
src/fx.py        rupee watch: fetch, checks, anomaly flags, summary
src/weekly.py    weekly brief: facts, AI bullets, number check
lakehouse/       PySpark + Delta notebooks (Fabric git format) and a local runner
powerbi/         Power BI project: TMDL model, PBIR report, CSV extracts (scripts/build_powerbi.py)
eval/runs/       saved test runs, one per model and prompt
app/             Streamlit app
docs/memo.md     one-page decision memo
```

## Next upgrades

Run the lakehouse in a Fabric workspace and point the Power BI model at its gold tables.
