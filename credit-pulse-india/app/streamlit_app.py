"""Credit Pulse India: where Indian bank credit is growing, how asset quality looks,
and a Gemini assistant that answers questions with read-only SQL."""

import json
import os
import sys
import tempfile
from pathlib import Path

import duckdb
import pandas as pd
import streamlit as st

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from app import charts  # noqa: E402
from src.assistant import PROMPT_VERSION, PROMPTS, AssistantError, Gemini, Groq, ask  # noqa: E402
from src.build import METRICS, build  # noqa: E402

st.set_page_config(page_title="Credit Pulse India", page_icon="₹", layout="wide")
st.html((Path(__file__).with_name("styles.css")).read_text(encoding="utf-8"))

SESSION_QUESTION_LIMIT = 15
EXAMPLES = [
    "Which of the four main sectors grew fastest year on year in the latest month?",
    "How much did loans against gold jewellery grow in October 2026?",
    "Which bank group had the highest gross NPA ratio in 2024-25?",
    "What is HDFC Bank's gross NPA ratio?",
]


def setting(name, default=""):
    if os.environ.get(name):
        return os.environ[name]
    try:
        return st.secrets.get(name, default)
    except (FileNotFoundError, KeyError, Exception):
        return default


def make_llm(provider):
    if provider == "Groq":
        return Groq(setting("GROQ_API_KEY"), setting("GROQ_MODEL") or None)
    return Gemini(setting("GEMINI_API_KEY"), setting("GEMINI_MODEL") or None)


def providers():
    return [p for p, k in (("Gemini", "GEMINI_API_KEY"), ("Groq", "GROQ_API_KEY")) if setting(k)]


@st.cache_resource
def _database(version: str):
    folder = tempfile.mkdtemp(prefix="credit-pulse-")
    return build(Path(folder) / "credit_pulse.duckdb")


def database():
    """Rebuilt when the build code or raw data change, so a hot redeploy never serves an old schema."""
    root = Path(__file__).resolve().parents[1]
    files = [root / "src" / "build.py", root / "src" / "dq.py", *sorted((root / "data" / "raw").rglob("*.csv"))]
    return _database("|".join(f"{f.name}:{f.stat().st_mtime_ns}:{f.stat().st_size}" for f in files))


@st.cache_data
def _q(sql, db_path):
    with duckdb.connect(db_path, read_only=True) as con:
        return con.execute(sql).df()


def q(sql):
    return _q(sql, str(database()))


def lakh_cr(x):
    return f"{x / 100000:,.1f}"


db = database()
latest = q("SELECT * FROM v_credit_latest")
row = latest.set_index("sector_code")
month = pd.Timestamp(latest["data_month"].iloc[0])
as_of = pd.Timestamp(latest["as_of_date"].iloc[0])

st.markdown(
    f"""
<div class="hero">
  <div>
    <div class="context">RBI data · sector credit to {month:%B %Y} · NPAs to March 2025</div>
    <h1>Credit Pulse India</h1>
    <p>Where Indian bank lending is growing, how bad loans have moved, and an AI analyst that answers in SQL you can check.</p>
  </div>
  <div class="ref"><strong>{row.loc['I', 'yoy_growth_pct']:.1f}%</strong><span>bank credit growth, year on year</span></div>
</div>
""",
    unsafe_allow_html=True,
)

tab_overview, tab_drill, tab_npa, tab_fx, tab_brief, tab_ask, tab_rules, tab_quality, tab_defs, tab_eval = st.tabs(
    ["Overview", "Sector drill-down", "Bad loans (NPA)", "Rupee watch", "Weekly brief", "Ask the data", "Ask RBI rules", "Data quality",
     "Definitions", "AI accuracy test"]
)

with tab_overview:
    c1, c2, c3, c4 = st.columns(4)
    c1.metric("Bank credit, ₹ lakh crore", lakh_cr(row.loc["I", "outstanding_cr"]), f"{row.loc['I', 'yoy_growth_pct']:.1f}% y-o-y")
    c2.metric("Non-food credit, ₹ lakh crore", lakh_cr(row.loc["III", "outstanding_cr"]), f"{row.loc['III', 'yoy_growth_pct']:.1f}% y-o-y")
    c3.metric("Added in 12 months, ₹ lakh crore", lakh_cr(row.loc["I", "yoy_change_cr"]))
    c4.metric("Latest reporting date", f"{as_of:%d %b %Y}")

    st.subheader("Credit growth sped up in all four sectors during 2026, led by services")
    trend = q("SELECT data_month, sector_name, yoy_growth_pct FROM fact_credit_monthly WHERE sector_code IN ('1','2','3','4')")
    st.altair_chart(charts.sector_growth_trend(trend), width='stretch')
    st.caption("Year-on-year growth, with both numbers taken from the same RBI release, so a later reclassification affects both sides equally.")

    left, right = st.columns(2)
    with left:
        st.subheader("Where the new money went")
        inc = latest[(latest["parent_code"].isin(["3", "4"])) | (latest["sector_code"].isin(["1", "2.1", "2.2", "2.3"]))]
        inc = inc.assign(added_lakh_cr=inc["yoy_change_cr"] / 100000).nlargest(10, "added_lakh_cr")
        st.altair_chart(charts.ranked_bars(inc, "added_lakh_cr", "sector_name", "Added in 12 months, ₹ lakh crore", fmt=",.2f"),
                        width='stretch')
        st.caption(f"Top 10 lines by rupees added in the 12 months to {month:%B %Y}.")
    with right:
        st.subheader("Mix of sector-wise credit")
        share = q("SELECT data_month, sector_name, share_of_sector_credit_pct AS share FROM v_segment_share")
        months = sorted(share["data_month"].unique())
        pick = share[share["data_month"].isin([months[-1], months[-13]])].copy()
        pick["period"] = pick["data_month"].map({months[-1]: "Latest", months[-13]: "A year earlier"})
        st.altair_chart(charts.share_bars(pick), width='stretch')
        st.caption("The four main sectors as a share of their combined total.")

    with st.expander("Table view"):
        st.dataframe(latest[["sector_code", "sector_name", "outstanding_cr", "year_ago_outstanding_cr", "yoy_growth_pct", "yoy_change_cr"]],
                     hide_index=True, width='stretch')
    st.caption("Source: RBI, Sectoral Deployment of Bank Credit (Statement 1), monthly releases Dec 2024 to Oct 2026. "
               "Sector data cover 41 banks with about 95% of non-food credit.")

with tab_drill:
    segment = st.segmented_control("Segment", ["Personal loans", "Services", "Industry", "Priority sector"], default="Personal loans")
    seg = latest[(latest["segment"] == segment) & (latest["level"] >= (1 if segment == "Priority sector" else 2))]
    seg = seg[~seg["sector_code"].isin(["3.7.1", "3.7.2", "3.9.1", "3.9.2"])]
    l, r = st.columns(2)
    with l:
        st.subheader("Growth, year on year")
        st.altair_chart(charts.ranked_bars(seg, "yoy_growth_pct", "sector_name", "Growth, %", fmt=".1f"), width='stretch')
    with r:
        st.subheader("Size today")
        seg2 = seg.assign(size_lakh_cr=seg["outstanding_cr"] / 100000)
        st.altair_chart(charts.ranked_bars(seg2, "size_lakh_cr", "sector_name", "Outstanding, ₹ lakh crore", fmt=",.2f"),
                        width='stretch')
    pick = st.selectbox("See one line over time", seg.sort_values("yoy_growth_pct", ascending=False)["sector_name"].tolist())
    hist = q(f"SELECT data_month, outstanding_cr, yoy_growth_pct FROM fact_credit_monthly WHERE sector_name = '{pick.replace(chr(39), '')}' ORDER BY 1")
    st.line_chart(hist.set_index("data_month")[["yoy_growth_pct"]], y_label="Year-on-year growth, %", x_label="")
    if segment == "Services":
        st.info("Transport operators and vehicle loans were reclassified in RBI's September 2026 release. "
                "Growth rates stay comparable because each uses one release, but the level of transport credit drops by about a quarter from that month. See Data quality, check C10.")

with tab_npa:
    npa = q("SELECT * FROM fact_npa_bank_group ORDER BY year_end_march")
    scb = npa[npa["bank_group"] == "Scheduled Commercial Banks"].set_index("year_end_march")
    a, b, c = st.columns(3)
    a.metric("Gross NPA ratio, March 2025", f"{scb.loc[2025, 'gnpa_ratio_pct']:.1f}%", f"{scb.loc[2025, 'gnpa_ratio_pct'] - scb.loc[2024, 'gnpa_ratio_pct']:+.1f} pp", delta_color="inverse")
    b.metric("Net NPA ratio, March 2025", f"{scb.loc[2025, 'nnpa_ratio_pct']:.1f}%", f"{scb.loc[2025, 'nnpa_ratio_pct'] - scb.loc[2024, 'nnpa_ratio_pct']:+.1f} pp", delta_color="inverse")
    c.metric(f"Peak gross NPA ratio, March {scb['gnpa_ratio_pct'].idxmax()}", f"{scb['gnpa_ratio_pct'].max():.1f}%")
    st.subheader("Bad loans fell from 11.2% in 2018 to 2.2% in 2025; small finance banks moved the other way last year")
    st.altair_chart(charts.npa_trend(npa), width='stretch')
    st.caption("Source: RBI Handbook of Statistics on the Indian Economy 2025-26, Table 50. End-March; 2024-25 provisional. "
               "Includes the HDFC merger from July 2023.")
    st.subheader("Where public sector banks' bad loans sit")
    mix = q("SELECT bank_group, year_end_march, agriculture_pct, mse_pct, other_priority_pct, non_priority_pct, total_gnpa_cr FROM fact_npa_sector_mix ORDER BY bank_group, year_end_march")
    st.dataframe(mix.rename(columns={"agriculture_pct": "Agriculture %", "mse_pct": "Micro & small firms %",
                                     "other_priority_pct": "Other priority %", "non_priority_pct": "Non-priority %",
                                     "total_gnpa_cr": "Total gross NPA, ₹ crore"}), hide_index=True, width='stretch')
    st.caption("Share of each group's gross NPAs, end-March. Source: RBI Report on Trend and Progress of Banking 2024-25, Table IV.20 (domestic operations).")
    with st.expander("Table view"):
        st.dataframe(npa, hide_index=True, width='stretch')

    fsr = q("SELECT * FROM fact_npa_fsr ORDER BY half_year_end")
    if len(fsr):
        broad = fsr[(fsr["breakdown"] == "Broad sector") & (fsr["bank_group"] == "All SCBs")]
        last = broad["half_year_end"].max()
        latest = broad[broad["half_year_end"] == last].set_index("category")
        st.subheader(f"By sector, farm loans go bad most: {latest.loc['Agriculture', 'gnpa_ratio_pct']:.1f}% "
                     f"in {pd.Timestamp(last):%B %Y}, and {latest.loc['Agriculture', 'share_of_gnpa_pct']:.0f}% of all bad loans")
        st.altair_chart(charts.fsr_sector_trend(broad), width='stretch')
        st.caption("All scheduled commercial banks, half-yearly. Filled points are values RBI printed; hollow points were "
                   "read from the bar heights in the same charts (within about 0.1 pp). Source: RBI Financial Stability "
                   "Report, June 2026 and December 2025, Chart 2.3.")
        left, right = st.columns(2)
        with left:
            ind = fsr[(fsr["breakdown"] == "Industry sub-sector") & (fsr["half_year_end"] == last)]
            st.markdown(f"**Industry sub-sectors, {pd.Timestamp(last):%B %Y}**")
            st.altair_chart(charts.ranked_bars(ind, "gnpa_ratio_pct", "category", "Gross NPA ratio, %", fmt=".1f"),
                            width='stretch')
        with right:
            pl = fsr[(fsr["breakdown"] == "Personal loan type") & (fsr["half_year_end"] == last)]
            st.markdown(f"**Personal loans by type and bank group, {pd.Timestamp(last):%B %Y}** (gross NPA ratio, %)")
            wide = pl.pivot_table(index="category", columns="bank_group", values="gnpa_ratio_pct")
            wide = wide[[c for c in ["All SCBs", "PSBs", "PVBs", "FBs"] if c in wide]].sort_values("All SCBs", ascending=False)
            st.dataframe(wide.style.format("{:.1f}", na_rep=""), width='stretch')
            st.caption("PSBs public sector, PVBs private sector, FBs foreign banks. A blank means RBI shows no bar.")
        with st.expander("All FSR values with where each came from"):
            st.dataframe(fsr, hide_index=True, width='stretch')

with tab_ask:
    st.subheader("Ask a question about the data")
    st.write("The assistant writes one SQL query, a guard checks it (one SELECT, approved tables only), "
             "and it runs on a read-only copy. You always see the SQL. If the data can't answer, it says so.")
    available = providers()
    key = bool(available)
    if not key:
        st.warning("The assistant is off because no API key is set. The owner adds GEMINI_API_KEY or GROQ_API_KEY in the app's Streamlit secrets.")
        provider = None
    elif len(available) == 1:
        provider = available[0]
    else:
        provider = st.radio("Model", available, horizontal=True,
                            help="Both answer with the same prompt; the accuracy tab compares them.")
    st.session_state.setdefault("history", [])
    st.session_state.setdefault("asked", 0)
    cols = st.columns(len(EXAMPLES))
    chosen = None
    for col, ex in zip(cols, EXAMPLES):
        if col.button(ex, width='stretch', disabled=not key):
            chosen = ex
    typed = st.chat_input("Ask about bank credit or NPAs", disabled=not key)
    question = typed or chosen
    if question:
        if st.session_state["asked"] >= SESSION_QUESTION_LIMIT:
            st.error(f"This demo allows {SESSION_QUESTION_LIMIT} questions per visit to protect the free API quota. Reload the page to start again.")
        else:
            st.session_state["asked"] += 1
            with st.spinner(f"Asking {provider} and running the query"):
                try:
                    llm = make_llm(provider)
                    st.session_state["history"].insert(0, ask(question, llm, db))
                except AssistantError as exc:
                    st.error(str(exc))
    for ans in st.session_state["history"]:
        with st.container(border=True):
            st.markdown(f"**{ans.question}**")
            if ans.action == "refuse":
                st.info(f"Not answerable from this data: {ans.reason}")
            elif ans.error:
                st.error(ans.error)
                if ans.sql:
                    st.code(ans.sql, language="sql")
            else:
                if len(ans.rows) == 1 and len(ans.columns) == 1:
                    st.metric(ans.columns[0], f"{ans.rows[0][0]:,}" if isinstance(ans.rows[0][0], (int, float)) else ans.rows[0][0])
                else:
                    st.dataframe(pd.DataFrame(ans.rows, columns=ans.columns), hide_index=True, width='stretch')
                if ans.note:
                    st.caption(ans.note)
                st.code(ans.sql, language="sql")
            st.caption(f"Model {ans.model} · prompt {PROMPT_VERSION} · {ans.latency_s}s")

FX_LIVE = ("https://raw.githubusercontent.com/akanksha-ghadage/AI-projects/main/"
           "credit-pulse-india/data/fx/fbil_rates.csv")


@st.cache_data(ttl=3600, show_spinner=False)
def fx_rates():
    """The daily GitHub Action commits new rates to main; read those, or the copy in this deploy."""
    from src.fx import RATES

    try:
        return pd.read_csv(FX_LIVE, storage_options={"User-Agent": "credit-pulse-india"}), "GitHub (updated each weekday evening)"
    except Exception:
        return pd.read_csv(RATES), "the copy saved with this app"


with tab_fx:
    from datetime import date as _date

    from src.fx import CURRENCIES, MIN_MOVE_ALERT, WINDOW, Z_ALERT, checks, detect, summary

    st.subheader("Rupee watch: unusual daily moves in FBIL reference rates")
    st.write(f"A move is flagged when it is far outside the last {WINDOW} daily moves (robust z-score) **and** big enough "
             f"to matter. An alert needs z ≥ {Z_ALERT:.0f} and a move of at least {MIN_MOVE_ALERT}%. A GitHub Action "
             "runs this every weekday evening and opens an issue when there is an alert.")
    rates, fx_source = fx_rates()
    scored = detect(rates)
    dq = checks(rates, _date.today())
    text, _ = summary(scored, dq, _date.today())
    cur = st.radio("Currency", CURRENCIES, horizontal=True, key="fx_cur")
    st.altair_chart(charts.fx_chart(scored, cur), width='stretch')
    with st.container(border=True):
        st.markdown(text.split("\n", 1)[1])
    flagged = scored[(scored["level"] != "normal") & (scored["currency"] == cur)].sort_values("date", ascending=False)
    st.markdown(f"**Flagged days for {cur}** ({len(flagged)} since {scored['date'].min()})")
    st.caption("A positive move means the rupee weakened (more rupees per unit of the other currency).")
    st.dataframe(flagged[["date", "inr_per_unit", "move_pct", "z", "level", "record"]].fillna({"record": ""}).round(4), hide_index=True,
                 width='stretch', column_config={"inr_per_unit": "₹ per unit", "move_pct": "daily move %"})
    st.caption(f"Source: FBIL reference rates via the Frankfurter API, read from {fx_source}. "
               "The feed can lag FBIL by several days; the data check above says when it does.")


BRIEF_LIVE = ("https://raw.githubusercontent.com/akanksha-ghadage/AI-projects/main/"
              "credit-pulse-india/data/weekly/latest.json")


@st.cache_data(ttl=3600, show_spinner=False)
def saved_brief():
    """The Monday GitHub Action commits the brief to main; read that, or the copy in this deploy."""
    import json as _json
    from urllib.request import Request as _Req, urlopen as _open

    from src.weekly import WEEKLY

    try:
        with _open(_Req(BRIEF_LIVE, headers={"User-Agent": "credit-pulse-india"}), timeout=10) as resp:
            return _json.load(resp)
    except Exception:
        path = WEEKLY / "latest.json"
        return _json.loads(path.read_text(encoding="utf-8")) if path.exists() else None


def show_brief(b):
    with st.container(border=True):
        st.markdown(f"### {b['headline']}")
        by = "Built from the facts (no AI)" if b["written_by"] == "template" else f"Written by {b['written_by']}"
        st.caption(f"Week ending {b['week_ending']} · {by} · prompt {b.get('prompt_version', '')}")
        for x in b["bullets"]:
            st.markdown(f"- {x['text']} <span style='color:#6b7280;font-size:0.85em'>({', '.join(x['facts'])})</span>",
                        unsafe_allow_html=True)
        if b.get("note"):
            st.caption(b["note"])
    if b.get("dropped"):
        with st.expander(f"Dropped by the number check ({len(b['dropped'])})"):
            for x in b["dropped"]:
                st.markdown(f"- ~~{x['text']}~~ · {x['why']}")
    with st.expander(f"The {len(b['facts'])} facts the brief may use"):
        st.dataframe(pd.DataFrame(b["facts"])[["id", "topic", "text"]], hide_index=True, width='stretch')


with tab_brief:
    from dataclasses import asdict as _asdict

    from src.weekly import facts as brief_facts, write as write_brief

    st.subheader("Weekly brief: an AI summary that can only use checked numbers")
    st.write("Every Monday a GitHub Action pulls about ten facts from the credit data and the rupee watch, asks the "
             "model for a headline and up to five bullets that cite those facts, and drops any bullet with a number "
             "that isn't in the facts it cites. If no bullets survive, the brief is built from the facts directly.")
    brief = saved_brief()
    if brief:
        show_brief(brief)
    else:
        st.info("No brief has been saved yet. The first one is written on Monday.")
    st.markdown("**Write a fresh brief now**")
    avail = providers()
    if not avail:
        st.caption("Needs GEMINI_API_KEY or GROQ_API_KEY in the app's secrets.")
    else:
        prov = st.radio("Model", avail, horizontal=True, key="brief_model")
        if st.button("Write brief", key="brief_go"):
            with st.spinner("Writing and checking..."):
                fx_now, _ = fx_rates()
                fresh = write_brief(brief_facts(database(), fx_now), make_llm(prov))
            st.session_state["fresh_brief"] = _asdict(fresh)
        if st.session_state.get("fresh_brief"):
            show_brief(st.session_state["fresh_brief"])
            st.caption("This preview is not saved; the Monday run saves the official one.")


RULE_EXAMPLES = [
    "When does a loan become a non-performing asset?",
    "What loan-to-value ratio applies to small gold loans?",
    "Why did RBI raise risk weights on personal loans and bank lending to NBFCs?",
    "Which bank's shares should I buy?",
]


@st.cache_resource
def circular_index():
    from src.rag import CHUNKS, Index

    return Index.load() if CHUNKS.exists() else None


with tab_rules:
    from src.rag import answer as rag_answer, page_link

    st.subheader("Ask about RBI rules, with the page each answer comes from")
    st.write("Questions here are answered only from a small library of RBI circulars. A search picks the five most "
             "relevant passages, the model answers from those alone and cites them, and every citation links to the "
             "page in RBI's PDF. If the circulars don't cover it, the assistant says so.")
    index = circular_index()
    if index is None:
        st.info("The circular library hasn't been built yet.")
    else:
        docs = sorted({(c["title"], c["issued"], c["url"]) for c in index.chunks}, key=lambda d: d[1])
        with st.expander(f"Library: {len(docs)} RBI documents, {len(index.chunks)} passages"):
            for title, issued, url in docs:
                st.markdown(f"- [{title}]({url}) ({issued})")
            from src.rag import retrieval_eval

            scores = retrieval_eval(index)
            st.caption(f"Search test: for 10 questions with a hand-checked page, the right page is the top result "
                       f"{scores['hit@1']} times and in the top five {scores['hit@5']} times (eval/rag_questions.json).")
        available = providers()
        rprovider = None
        if not available:
            st.warning("Answers are off because no API key is set.")
        elif len(available) == 1:
            rprovider = available[0]
        else:
            rprovider = st.radio("Model", available, horizontal=True, key="rag_model")
        st.session_state.setdefault("rag_history", [])
        cols = st.columns(len(RULE_EXAMPLES))
        rchosen = None
        for col, ex in zip(cols, RULE_EXAMPLES):
            if col.button(ex, width='stretch', disabled=not available, key=f"rag_{ex}"):
                rchosen = ex
        rtyped = st.text_input("Your question about RBI rules", disabled=not available)
        rquestion = rchosen or (rtyped if st.button("Ask", disabled=not available) else None)
        if rquestion:
            if st.session_state["asked"] >= SESSION_QUESTION_LIMIT:
                st.error(f"This demo allows {SESSION_QUESTION_LIMIT} questions per visit to protect the free API quota.")
            else:
                st.session_state["asked"] += 1
                with st.spinner("Searching the circulars and asking the model"):
                    try:
                        st.session_state["rag_history"].insert(0, rag_answer(rquestion, make_llm(rprovider), index))
                    except AssistantError as exc:
                        st.error(str(exc))
        for ra in st.session_state["rag_history"]:
            with st.container(border=True):
                st.markdown(f"**{ra.question}**")
                if ra.action == "answer":
                    st.markdown(ra.text)
                    for c in ra.citations:
                        with st.expander(f"[{c['n']}] {c['title']}, page {c['page']}"):
                            st.write(c["text"])
                            st.markdown(f"[Open page {c['page']} of the PDF]({page_link(c)})")
                elif ra.action == "refuse":
                    st.info(f"Not answered: {ra.text}")
                elif ra.action == "not_found":
                    st.info("The circulars in this library don't cover that, so no answer was generated.")
                else:
                    st.error(ra.error)
                st.caption(f"Model {ra.model} · prompt r1 · {ra.latency_s}s")


with tab_quality:
    st.subheader("Data quality checks run on every build")
    dq = q("SELECT check_id AS id, status, description AS rule, detail FROM dq_results")
    p, w, f = (dq["status"] == s for s in ("PASS", "WARN", "FAIL"))
    a, b, c = st.columns(3)
    a.metric("Pass", int(p.sum()))
    b.metric("Warn (explained)", int(w.sum()))
    c.metric("Fail", int(f.sum()))
    st.dataframe(dq, hide_index=True, width='stretch')
    st.markdown("""
**What the warnings mean**
- **C10 restatements.** In the September 2026 release RBI cut the year-ago figure for transport operators by about ₹69,000 crore and raised vehicle loans by about ₹55,000 crore, a reclassification. That is why growth uses the year-ago number from the same release, not the number first published.
- **C11 big growth rates.** Gold loans (+73%) and fixed-deposit loans (+47%) really did grow this fast; they are flagged so nobody mistakes them for errors.
- **N04 two NPA tables.** The Handbook and the Trend and Progress report differ by 2.9% because the second counts domestic operations only.
- **HDFC merger.** The merger on 1 July 2023 inflated growth for a year. Every year-ago date here is after it, so no growth rate in this app is affected (check C12).
""")

with tab_defs:
    st.subheader("Metric definitions")
    st.dataframe(pd.DataFrame(METRICS), hide_index=True, width='stretch')
    st.markdown("""
**Coverage notes**
- Sector credit: 41 scheduled commercial banks, about 95% of non-food credit. Total, food and non-food credit cover all scheduled commercial banks.
- From December 2025 RBI reports the last day of the month instead of the last reporting Friday, so a few year-on-year pairs compare a month-end with a fortnight-end.
- NPA tables are annual (end-March). They are never joined to monthly credit at month level.
- A gross NPA is a loan with interest or principal overdue for more than 90 days (RBI income recognition and asset classification norms).
""")

def show_items(rep):
    if rep["items"]:
        st.dataframe(pd.DataFrame(rep["items"])[["id", "question", "passed", "why", "sql"]], hide_index=True, width='stretch')


with tab_eval:
    from src.evaluate import RUNS, comparison, run, run_filename

    st.subheader("Known-answer test: 30 questions")
    st.write("24 questions have a checked answer from a hand-written SQL query; 6 must be refused (single banks, forecasts, "
             "data not in the tables, a prompt injection and investment advice). A question passes only if the result matches exactly. "
             "Every model and prompt version answers the same 30 questions.")
    live_runs = Path(tempfile.gettempdir()) / "credit_pulse_runs"
    live_runs.mkdir(exist_ok=True)
    reports = [json.loads(f.read_text(encoding="utf-8")) for d in (RUNS, live_runs) if d.exists() for f in sorted(d.glob("*.json"))]
    if reports:
        st.markdown("**Models and prompt versions compared**")
        st.dataframe(pd.DataFrame(comparison(reports)), hide_index=True, width='stretch',
                     column_config={"median_latency_s": st.column_config.NumberColumn("median seconds", format="%.1f")})
        st.caption("Latency is the median per question, so one rate-limit wait doesn't skew it. "
                   "Runs started here last until the app restarts; committed runs live in eval/runs/.")
        labels = {f"{r['model']} · prompt {r['prompt_version']} · {r['run_at_utc']} UTC": r
                  for r in sorted(reports, key=lambda r: r["run_at_utc"], reverse=True)}
        rep = labels[st.selectbox("Show answers for", list(labels))]
        if rep.get("complete") is False:
            st.warning(f"Incomplete run: stopped after {rep['asked']} of {rep['total']} questions. {rep['stopped_because']}")
        show_items(rep)
        with st.expander("Full results as JSON"):
            st.code(json.dumps(rep, indent=2), language="json")
    else:
        st.info("No saved run yet.")
    with st.expander("Run the test now (owner only)"):
        c1, c2 = st.columns(2)
        run_provider = c1.selectbox("Model", ["Gemini", "Groq"])
        run_prompt = c2.selectbox("Prompt version", list(PROMPTS), index=list(PROMPTS).index(PROMPT_VERSION))
        code = st.text_input("Passcode", type="password")
        clicked = st.button("Run 30 questions")
        ready = False
        if clicked:
            key_name = "GROQ_API_KEY" if run_provider == "Groq" else "GEMINI_API_KEY"
            if not setting("EVAL_PASSCODE"):
                st.error("EVAL_PASSCODE is not set in this app's Streamlit secrets.")
            elif not setting(key_name):
                st.error(f"{key_name} is not set in this app's Streamlit secrets.")
            elif code.strip() != str(setting("EVAL_PASSCODE")).strip():
                st.error("That passcode does not match EVAL_PASSCODE in the app's secrets.")
            else:
                ready = True
                st.info("Running. This takes 5 to 15 minutes on a free tier; keep this tab open.")
        if ready:
            bar = st.progress(0.0)
            status = st.empty()
            rep = run(db, make_llm(run_provider), prompt_version=run_prompt,
                      progress=lambda i, n, it: (bar.progress(i / n, text=f"{i}/{n}"), status.empty()),
                      notice=status.info)
            name = run_filename(rep)
            (live_runs / name).write_text(json.dumps(rep, indent=2))
            if not rep["complete"]:
                st.warning(f"Stopped after {rep['asked']} of {rep['total']} questions. {rep['stopped_because']}")
            st.metric("Score", f"{rep['score']}/{rep['total']}")
            st.caption(f"Model {rep['model']} · prompt {rep['prompt_version']}")
            st.download_button(f"Download {name}", json.dumps(rep, indent=2), name)
            st.caption("Reload the page to see this run in the comparison table.")
