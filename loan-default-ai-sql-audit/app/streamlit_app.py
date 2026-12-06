"""Credit risk dashboard and aggregate-only text-to-SQL demo."""

import json
import os
import sqlite3
import sys
import tempfile
from pathlib import Path

import altair as alt
import pandas as pd
import streamlit as st

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from src.llm import Model, ModelError, extract_sql
from src.public_demo import RELATIONS, SCHEMA, build_aggregate_db, reserve_question
from src.query import QueryError, run_query
from src.settings import DATA, REPORTS

st.set_page_config(page_title="Credit risk lab", page_icon="▦", layout="wide")

TEAL = "#12766e"
INK = "#13283d"
BLUE = "#476a9b"
MUTED = "#53677d"
GRID = "#dee7ef"
DATA_PATH = REPORTS / "data"
SCOREBOARD = REPORTS / "audit" / "scoreboard.json"
SOURCE = "**Source** I-Cheng Yeh, [Default of Credit Card Clients](https://doi.org/10.24432/C55S3H), UCI · [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). Data reshaped and aggregated."
EXAMPLES = {
    "What was the next-month default rate?":
        "SELECT accounts, defaults, default_rate FROM demo.portfolio",
    "How did default rates vary by number of delayed months?":
        "SELECT segment AS delayed_month_band, accounts, defaults, default_rate\n"
        "FROM demo.segments\nWHERE segment_type = 'Delayed months'\nORDER BY sort_order",
    "Which month had the highest share of accounts with a positive delay?":
        "SELECT activity_month, delayed_account_months, delay_rate\n"
        "FROM demo.monthly_portfolio\nORDER BY delay_rate DESC, activity_month\nLIMIT 1",
}

st.markdown(
    """
    <style>
      .block-container {max-width: 1200px; padding-top: 2.2rem; padding-bottom: 2rem;}
      h1 {letter-spacing: -0.045em; font-weight: 800 !important;}
      h2 {letter-spacing: -0.022em;}
      [data-testid="stMetric"] {
        min-height: 92px; padding: 14px 17px 12px;
        background: #fff; border: 1px solid #dce6ef; border-radius: 10px;
      }
      [data-testid="stMetricValue"] {font-size: 1.8rem; letter-spacing: -0.055em;}
      [data-testid="stTabs"] [role="tab"] {font-weight: 650;}
      a {text-underline-offset: 3px;}
    </style>
    """,
    unsafe_allow_html=True,
)


@st.cache_data
def get_csv(name):
    return pd.read_csv(DATA_PATH / f"{name}.csv")


@st.cache_data
def get_json(path):
    return json.loads(path.read_text())


@st.cache_resource
def demo_database():
    directory = tempfile.TemporaryDirectory(prefix="credit-demo-")
    path = Path(directory.name) / "aggregate.duckdb"
    build_aggregate_db(path)
    return path, directory


def setting(name, default=""):
    if name in os.environ:
        return os.environ[name]
    try:
        return st.secrets.get(name, default)
    except FileNotFoundError:
        return default


def format_chart(chart):
    return (
        chart.configure_view(stroke=None)
        .configure_axis(labelColor=MUTED, titleColor=INK, gridColor=GRID, domain=False, ticks=False)
        .configure(background="transparent")
    )


def rate(value):
    return f"{value:.1%}"


def segment_chart(frame, baseline):
    order = frame["segment"].tolist()
    bars = alt.Chart(frame).mark_bar(color=TEAL, cornerRadiusEnd=5, size=23).encode(
        x=alt.X("default_rate:Q", title="Next-month default rate", axis=alt.Axis(format=".0%")),
        y=alt.Y("segment:N", title=None, sort=order),
        tooltip=[
            alt.Tooltip("segment:N", title="Segment"),
            alt.Tooltip("accounts:Q", title="Accounts", format=","),
            alt.Tooltip("defaults:Q", title="Defaults", format=","),
            alt.Tooltip("default_rate:Q", title="Default rate", format=".2%"),
            alt.Tooltip("lower_95:Q", title="95% interval, lower", format=".2%"),
            alt.Tooltip("upper_95:Q", title="95% interval, upper", format=".2%"),
        ],
    )
    line = alt.Chart(pd.DataFrame({"portfolio_rate": [baseline]})).mark_rule(
        color=INK, strokeDash=[5, 5], size=1.5
    ).encode(x="portfolio_rate:Q")
    return format_chart((bars + line).properties(height=205))


def history_chart(frame):
    return format_chart(
        alt.Chart(frame).mark_line(color=TEAL, point=alt.OverlayMarkDef(filled=True, size=55)).encode(
            x=alt.X("yearmonth(activity_month):T", title="Activity month", axis=alt.Axis(format="%b")),
            y=alt.Y("delay_rate:Q", title="Share with delay", axis=alt.Axis(format=".0%")),
            tooltip=[
                alt.Tooltip("yearmonth(activity_month):T", title="Month", format="%b %Y"),
                alt.Tooltip("delayed_account_months:Q", title="Accounts with delay", format=","),
                alt.Tooltip("delay_rate:Q", title="Share with delay", format=".2%"),
            ],
        ).properties(height=205)
    )


def calibration_chart(scores):
    data = scores.melt(
        id_vars=["decile"], value_vars=["observed_default_rate", "average_prediction"],
        var_name="series", value_name="default_rate",
    )
    data["series"] = data["series"].map(
        {"observed_default_rate": "Observed default rate", "average_prediction": "Mean model score"}
    )
    return format_chart(
        alt.Chart(data).mark_line(point=True).encode(
            x=alt.X("decile:O", title="Risk decile (1 = highest)", axis=alt.Axis(labelAngle=0)),
            y=alt.Y("default_rate:Q", title="Probability or rate", axis=alt.Axis(format=".0%")),
            color=alt.Color("series:N", title=None, scale=alt.Scale(
                domain=["Observed default rate", "Mean model score"], range=[TEAL, BLUE]
            ), legend=alt.Legend(orient="top")),
            strokeDash=alt.StrokeDash("series:N", legend=None),
            tooltip=[
                alt.Tooltip("decile:O", title="Decile"),
                alt.Tooltip("series:N", title="Series"),
                alt.Tooltip("default_rate:Q", title="Rate", format=".2%"),
            ],
        ).properties(height=215)
    )


def risk_dashboard():
    portfolio = get_csv("portfolio").iloc[0]
    metrics = get_json(DATA_PATH / "model.json")
    scores = get_csv("deciles")
    best = scores.iloc[0]
    cards = st.columns(4)
    cards[0].metric("Credit-card accounts", f"{portfolio.accounts:,.0f}")
    cards[1].metric("Next-month default rate", rate(portfolio.default_rate))
    cards[2].metric("Holdout ROC AUC", f"{metrics['roc_auc']:.3f}")
    cards[3].metric("Defaults in highest-risk 10%", rate(best.cumulative_default_capture))
    st.write("")
    one, two = st.columns([1.25, 1], gap="large")
    with one:
        st.subheader("Default rate by segment")
        segment_type = st.selectbox(
            "Break down by", ["Delayed months", "Credit limit", "September status",
                              "April–August history", "September bill"]
        )
        segments = get_csv("segments")
        segment = segments[segments["segment_type"] == segment_type].sort_values("sort_order")
        st.altair_chart(segment_chart(segment, portfolio.default_rate), width="stretch")
        st.caption(f"Dashed line = {rate(portfolio.default_rate)} portfolio default rate. Hover for counts and 95% intervals.")
    with two:
        st.subheader("Payment delays by month")
        st.caption("April–September 2005 repayment history")
        st.altair_chart(history_chart(get_csv("monthly_portfolio")), width="stretch")
    st.divider()
    one, two = st.columns([1.05, 1], gap="large")
    with one:
        st.subheader("How predicted risk compares with outcomes")
        st.altair_chart(calibration_chart(scores), width="stretch")
        st.caption(f"Holdout only · {metrics['holdout_accounts']:,} accounts · September was the last feature month.")
    with two:
        st.subheader("Risk deciles")
        st.dataframe(
            scores[["decile", "accounts", "defaults", "observed_default_rate", "lift"]].rename(columns={
                "decile": "Decile", "accounts": "Accounts", "defaults": "Defaults",
                "observed_default_rate": "Observed rate", "lift": "Lift",
            }).style.format({"Observed rate": "{:.1%}", "Lift": "{:.2f}×"}),
            hide_index=True, width="stretch", height=282,
        )
    if setting("CREDIT_LOCAL_DRILLDOWN") == "1" and (DATA / "holdout_accounts.csv").exists():
        st.subheader("Local account drill-down")
        holdout = pd.read_csv(DATA / "holdout_accounts.csv")
        decile = st.selectbox("Filter holdout by decile", list(range(1, 11)))
        st.dataframe(
            holdout[holdout["decile"] == decile].style.format({"predicted_probability": "{:.1%}"}),
            hide_index=True, width="stretch",
        )


def ask_page():
    model_url = setting("SQL_MODEL_BASE_URL")
    model_name = setting("SQL_MODEL_NAME")
    left, right = st.columns([1.8, 1], gap="large")
    with left:
        st.subheader("Ask the credit data")
        example = st.selectbox("Try a saved question", list(EXAMPLES))
        if st.button("Run example"):
            st.session_state.query_result = (example, EXAMPLES[example], "Saved example")
        if model_url and model_name:
            with st.form("question"):
                question = st.text_input("Ask your own question", max_chars=480, placeholder="How many accounts defaulted?")
                submit = st.form_submit_button("Generate SQL and run", type="primary")
            if submit:
                st.session_state.pop("query_result", None)
                if not question.strip():
                    st.info("Enter a question about credit limits, payment delays, or default rates.")
                else:
                    try:
                        quota = reserve_question(
                            Path(setting("SQL_USAGE_DB", str(DATA / "usage.sqlite"))),
                            int(setting("SQL_DAILY_CAP", 40)), float(setting("SQL_COOLDOWN_SECONDS", 3)),
                        )
                        if quota:
                            st.warning(quota)
                        else:
                            with st.spinner("Writing SQL…"):
                                text, finish = Model(model_url, model_name, setting("SQL_MODEL_API_KEY")).generate(
                                    SCHEMA, question.strip()
                                )
                            if finish == "length":
                                st.warning("The SQL draft was incomplete. Try a shorter question.")
                            else:
                                st.session_state.query_result = (question.strip(), extract_sql(text), model_name)
                    except (ModelError, OSError, sqlite3.Error, ValueError):
                        st.error("Live SQL generation is unavailable right now. Saved examples still work.")
        else:
            st.caption("Saved examples run against the data. Connect a model endpoint to ask a new question.")
        if "query_result" in st.session_state:
            label, sql, source = st.session_state.query_result
            st.markdown("**" + label.replace("*", "\\*") + "**")
            st.caption(source)
            st.code(sql, language="sql")
            try:
                path, _ = demo_database()
                result = run_query(path, sql, RELATIONS)
                answer = pd.DataFrame(result["rows"], columns=result["columns"])
                st.dataframe(answer, hide_index=True, width="stretch")
                st.caption("Rates are decimal shares. Amounts are in New Taiwan dollars.")
            except QueryError:
                st.warning("This SQL could not be run against the published aggregates. Try a simpler question.")
    with right:
        st.subheader("SQL audit")
        scoreboard(compact=True)


def scoreboard(compact=False):
    if not SCOREBOARD.exists():
        st.info("Audit scoreboard will appear when both runs are reviewed.")
        return
    score = get_json(SCOREBOARD)
    raw, semantic = [score["phases"][phase] for phase in ("raw", "semantic")]
    before, after = st.columns(2)
    before.metric("Raw schema", f"{raw['correct']}/{raw['total']}")
    after.metric("Documented views", f"{semantic['correct']}/{semantic['total']}")
    improvement = (semantic["accuracy"] - raw["accuracy"]) * 100
    st.caption(f"{improvement:+.1f} percentage points on the same 30 questions and model.")
    if compact:
        st.caption("Review the generated grouping and denominator before using an answer.")
    if not compact:
        rows = [
            {"Error type": key, "Raw schema": numbers["raw"], "Documented views": numbers["semantic"]}
            for key, numbers in score["error_counts"].items()
        ]
        st.dataframe(rows, hide_index=True, width="stretch")
        st.caption(f"Benchmark model · {score['model']}")
        st.subheader("Question results")
        st.dataframe(
            [{"Question": item["id"], "Business question": item["question"],
              "Raw schema": item["raw"], "Documented views": item["semantic"]}
             for item in score["questions"]],
            hide_index=True, width="stretch",
        )


st.title("Credit risk lab")
st.caption("Taiwan credit cards · April–September 2005 history · October 2005 default")
risk_tab, ask_tab, audit_tab = st.tabs(["Risk dashboard", "Ask the data", "SQL audit"])
with risk_tab:
    risk_dashboard()
with ask_tab:
    ask_page()
with audit_tab:
    st.subheader("Before and after the dbt views")
    scoreboard()
st.divider()
st.caption(SOURCE)
