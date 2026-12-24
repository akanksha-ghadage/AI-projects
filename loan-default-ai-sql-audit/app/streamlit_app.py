"""Explore the credit portfolio, holdout model, and text-to-SQL audit."""

import json
import os
import sqlite3
import sys
import tempfile
from pathlib import Path

import pandas as pd
import streamlit as st

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.charts import calibration_chart, call_chart, capture_chart, error_chart, history_chart, risk_matrix, segment_chart
from src.explorer import (
    ALL_DELAYS, ALL_LIMITS, CALL_ORDERS, GROUPS, calls_worth_making, cohort_sql, cohort_totals, review_totals,
    select_cohorts,
)
from src.llm import Model, ModelError, extract_sql
from src.public_demo import RELATIONS, SCHEMA, build_aggregate_db, reserve_question
from src.query import QueryError, run_query
from src.settings import DATA, DELAY_BANDS, LIMIT_BANDS, REPORTS

st.set_page_config(page_title="Credit Risk Lab", page_icon="▦", layout="wide")
st.html(Path(__file__).with_name("styles.css").read_text())

DATA_PATH = REPORTS / "data"
AUDIT_PATH = REPORTS / "audit"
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
STATUS_LABELS = {
    "correct": "Correct",
    "wrong_result": "Wrong result",
    "query_error": "Query failed",
    "model_error": "No response",
}


@st.cache_data
def get_csv(name):
    return pd.read_csv(DATA_PATH / f"{name}.csv")


@st.cache_data
def get_json(path):
    return json.loads(path.read_text())


@st.cache_data
def audit_rows(phase):
    lines = (AUDIT_PATH / f"{phase}.jsonl").read_text().splitlines()
    return {item["id"]: item for item in map(json.loads, lines)}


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


def rate(value):
    return f"{value:.2%}"


def hero(portfolio):
    st.html(f"""
        <section class="credit-hero" aria-labelledby="credit-risk-lab">
          <div>
            <div class="credit-context">Taiwan credit cards · April–September 2005</div>
            <h1 id="credit-risk-lab">Credit Risk Lab</h1>
            <p class="credit-intro">See which customers a bank should call first, which repayment patterns came before default, and where AI-written SQL went wrong.</p>
          </div>
          <div class="credit-reference">
            <strong>{rate(portfolio.default_rate)}</strong>
            <span>October portfolio default rate</span>
          </div>
        </section>
    """)


def clear_matrix_selection():
    st.session_state.matrix_version = st.session_state.get("matrix_version", 0) + 1


def reset_cohort():
    st.session_state.cohort_limit = ALL_LIMITS
    st.session_state.cohort_delay = ALL_DELAYS
    clear_matrix_selection()


def apply_matrix_selection(key):
    tiles = st.session_state[key]["selection"].get("cohort", [])
    if tiles:
        st.session_state.cohort_limit = tiles[0]["limit_band"]
        st.session_state.cohort_delay = tiles[0]["delay_band"]


def risk_dashboard(portfolio):
    st.header("Portfolio explorer")
    controls = st.columns([1, 1, 0.55], vertical_alignment="bottom")
    limit_band = controls[0].selectbox(
        "Credit limit (NT$)", [ALL_LIMITS, *LIMIT_BANDS], key="cohort_limit", on_change=clear_matrix_selection
    )
    delay_band = controls[1].selectbox(
        "Delayed months", [ALL_DELAYS, *DELAY_BANDS], key="cohort_delay", on_change=clear_matrix_selection
    )
    controls[2].button("Reset filters", on_click=reset_cohort, width="stretch")
    cohorts = get_csv("limit_delay")
    filtered = select_cohorts(cohorts, limit_band, delay_band)
    accounts, defaults, selected_rate = cohort_totals(filtered)
    cards = st.columns(4)
    cards[0].metric("Accounts in view", f"{accounts:,}")
    cards[1].metric("Next-month defaults", f"{defaults:,}")
    cards[2].metric("Default rate", rate(selected_rate))
    cards[3].metric("vs. portfolio rate", f"{(selected_rate - portfolio.default_rate) * 100:+.2f} pp")

    one, two = st.columns([1.45, 1], gap="large")
    with one:
        with st.container(border=True):
            st.subheader("Credit limit × repayment delay")
            st.caption("Each cell shows its default rate. Select one to filter the figures above.")
            cohorts["in_scope"] = cohorts.index.isin(filtered.index)
            chart_key = f"risk_matrix_{st.session_state.get('matrix_version', 0)}"
            st.altair_chart(risk_matrix(cohorts), width="stretch", key=chart_key,
                            on_select=lambda: apply_matrix_selection(chart_key), selection_mode="cohort")
    with two:
        with st.container(border=True):
            st.subheader("Cohort summary")
            st.markdown(f"**{limit_band} · {delay_band}**")
            st.write(
                f"{defaults:,} of {accounts:,} accounts defaulted in October. "
                f"This group represents {accounts / portfolio.accounts:.1%} of the full portfolio."
            )
            st.dataframe(
                filtered[["limit_band", "delay_band", "accounts", "default_rate"]],
                hide_index=True, width="stretch", height=212,
                column_config={
                    "limit_band": "Credit limit", "delay_band": "Delayed months", "accounts": "Accounts",
                    "default_rate": st.column_config.NumberColumn("Default rate", format="percent"),
                },
            )
    with st.expander("Full portfolio repayment trends and segment comparisons"):
        left, right = st.columns(2, gap="large")
        with left:
            st.subheader("Default rates by segment")
            segment_type = st.selectbox(
                "Break down by", ["Delayed months", "Credit limit", "September status",
                                  "April–August history", "September bill"]
            )
            segments = get_csv("segments")
            frame = segments[segments["segment_type"] == segment_type].sort_values("sort_order")
            st.altair_chart(segment_chart(frame, portfolio.default_rate), width="stretch")
        with right:
            st.subheader("Payment delays by month")
            st.altair_chart(history_chart(get_csv("monthly_portfolio")), width="stretch")
        st.caption("These charts show the full portfolio. The dashed line marks its October default rate.")


def money(value):
    return f"NT${value / 1e6:.1f}m"


def call_page():
    st.header("Who should the bank call first?")
    st.write(
        "A collections team can only make so many calls. Most risk scores sort customers by chance of default. "
        "This page sorts them by **risk × balance** (chance of default times the amount they owe), then checks which "
        "list reached more of the money that went unpaid."
    )
    curves = get_csv("call_curves")
    summary = get_json(DATA_PATH / "calls.json")
    calls = st.slider("Calls the team can make", min_value=25, max_value=3000, step=25, value=750, key="calls",
                      help=f"Out of {summary['holdout_accounts']:,} customers the model had never seen.")
    now = curves[curves["calls"] == calls].set_index("order")
    best, risk = now.loc["risk_x_balance"], now.loc["risk"]
    cards = st.columns(4)
    cards[0].metric("Balance reached", f"{best.share_unpaid:.0%}", help="Share of the unpaid balance reached when calling by risk × balance.")
    cards[1].metric("Riskiest first", f"{risk.share_unpaid:.0%}")
    cards[2].metric("Extra balance reached", money(best.unpaid_reached - risk.unpaid_reached))
    cards[3].metric("Defaulters reached", f"{int(best.defaults_reached):,}",
                    delta=f"{int(best.defaults_reached - risk.defaults_reached):+,} vs riskiest first", delta_color="off",
                    help="Calling by balance reaches fewer defaulters, but they owe more.")

    left, right = st.columns([1.5, 1], gap="large")
    with left:
        with st.container(border=True):
            st.subheader("Same number of calls, four ways to order them")
            st.altair_chart(call_chart(curves[curves["calls"] <= 3000], CALL_ORDERS, calls), width="stretch")
    with right:
        with st.container(border=True):
            st.subheader("Why the order changes")
            st.markdown(
                "Two made-up customers:\n\n"
                "| | Asha | Ravi |\n|---|---|---|\n| Chance of default | 70% | 30% |\n"
                "| Balance | NT$5,000 | NT$200,000 |\n| **Risk × balance** | **NT$3,500** | **NT$60,000** |\n\n"
                "Asha is riskier, but Ravi has far more money at stake. Ravi gets the first call."
            )
            low, high = summary["ten_other_splits"]["risk_x_balance"]
            st.caption(
                f"With 750 calls, this order beat the other three in {summary['split_wins']} of 10 repeat tests. "
                f"It reached {low:.0%} to {high:.0%} of unpaid balance."
            )

    st.subheader("How many calls are worth making?")
    st.write("Enter your own numbers. The rule keeps calling while the expected saving is more than the cost of the call.")
    inputs = st.columns(2)
    cost = inputs[0].number_input("Cost of one call (NT$)", min_value=10, max_value=5000, value=500, step=10)
    saved = inputs[1].slider("Share of the unpaid balance one call saves", min_value=1, max_value=30, value=5, key="saved",
                             format="%d%%") / 100
    worth = calls_worth_making(curves, cost, saved)
    result = st.columns(3)
    result[0].metric("Calls to make", f"{worth['calls']:,}")
    result[1].metric("Saved, minus call costs", money(worth["net"]))
    result[2].metric("Same calls, riskiest first", money(worth["net_risk_order"]))
    st.caption("The dataset has no record of calls, so the share a call saves is your assumption, not a finding.")

    with st.expander("Is the list even across men, women and age groups?"):
        st.dataframe(
            get_csv("call_groups")[["group", "accounts", "default_rate", "share_called", "unpaid_reached"]],
            hide_index=True, width="stretch",
            column_config={
                "group": "Group", "accounts": "Customers",
                "default_rate": st.column_config.NumberColumn("Defaulted", format="percent"),
                "share_called": st.column_config.NumberColumn("Called (750 calls)", format="percent"),
                "unpaid_reached": st.column_config.NumberColumn("Unpaid balance reached", format="percent"),
            },
        )
        st.write(
            "The model never sees sex or age. The list still reaches less of the unpaid balance for customers "
            "under 30 (52%) than for those aged 30 to 39 (66%). A bank should look into that before using it."
        )
    with st.expander("What this can't tell you"):
        st.markdown(
            "- **It shows money reached, not money saved.** Nobody was called in this data.\n"
            "- **It is old and from one place:** Taiwan credit cards, 2005. A bank would need to retest it on its own customers.\n"
            "- **It is for offering help early,** such as a payment plan. It should not be used to refuse credit."
        )


def model_page():
    st.header("Risk review queue")
    scores = get_csv("deciles")
    metrics = get_json(DATA_PATH / "model.json")
    review_share = st.slider(
        "Share of the holdout to review", min_value=10, max_value=100, step=10, value=10, key="review_share",
        format="%d%%", help="The queue starts with the highest model scores and adds one risk decile at a time.",
    )
    count, defaults, queue_rate, capture = review_totals(scores, review_share)
    cards = st.columns(4)
    cards[0].metric("Accounts reviewed", f"{count:,}")
    cards[1].metric("Defaults captured", f"{defaults:,} of {metrics['holdout_defaults']:,}")
    cards[2].metric("Share of defaults captured", rate(capture))
    cards[3].metric("Default rate in queue", rate(queue_rate))

    left, right = st.columns(2, gap="large")
    with left:
        with st.container(border=True):
            st.subheader("Default capture by queue size")
            st.altair_chart(capture_chart(scores, review_share), width="stretch")
            st.caption("Dashed line shows expected capture if the same number of accounts were selected at random.")
    with right:
        with st.container(border=True):
            st.subheader("Predicted and observed risk")
            st.altair_chart(calibration_chart(scores), width="stretch")
            st.caption(
                f"Holdout ROC AUC {metrics['roc_auc']:.3f} · {metrics['holdout_accounts']:,} accounts · "
                "Decile 1 contains the highest scores."
            )

    with st.expander("View holdout deciles"):
        st.dataframe(
            scores[["decile", "accounts", "defaults", "observed_default_rate", "lift"]],
            hide_index=True, width="stretch",
            column_config={
                "decile": "Decile", "accounts": "Accounts", "defaults": "Defaults",
                "observed_default_rate": st.column_config.NumberColumn("Observed rate", format="percent"),
                "lift": st.column_config.NumberColumn("Lift", format="%.2f×"),
            },
        )
    if setting("CREDIT_LOCAL_DRILLDOWN") == "1" and (DATA / "holdout_accounts.csv").exists():
        st.subheader("Local account drill-down")
        holdout = pd.read_csv(DATA / "holdout_accounts.csv")
        decile = st.selectbox("Filter holdout by decile", list(range(1, 11)))
        st.dataframe(holdout[holdout["decile"] == decile], hide_index=True, width="stretch")


def output_table(result):
    answer = pd.DataFrame(result["rows"], columns=result["columns"])
    config = {
        field: st.column_config.NumberColumn(field.replace("_", " ").title(), format="percent")
        for field in answer.columns if field in {"default_rate", "delay_rate"}
    }
    st.dataframe(answer, column_config=config, hide_index=True, width="stretch")
    return answer


def run_and_store_query(label, sql, source):
    st.session_state.last_query = {"label": label, "sql": sql, "source": source, "result": None}
    try:
        path, _ = demo_database()
        st.session_state.last_query["result"] = run_query(path, sql, RELATIONS)
    except QueryError:
        return


def ask_ai(model_url, model_name):
    with st.form("question"):
        question = st.text_input("Ask your own question", max_chars=480, placeholder="How many accounts defaulted?")
        submit = st.form_submit_button("Generate SQL and run", type="primary")
    if not submit:
        return
    st.session_state.pop("last_query", None)
    if not question.strip():
        st.info("Enter a question about credit limits, payment delays, or default rates.")
        return
    try:
        quota = reserve_question(
            Path(setting("SQL_USAGE_DB", str(DATA / "usage.sqlite"))),
            int(setting("SQL_DAILY_CAP", 40)), float(setting("SQL_COOLDOWN_SECONDS", 3)),
        )
        if quota:
            st.warning(quota)
            return
        with st.spinner("Writing SQL…"):
            text, finish = Model(model_url, model_name, setting("SQL_MODEL_API_KEY")).generate(
                SCHEMA, question.strip()
            )
        if finish == "length":
            st.warning("The SQL draft was incomplete. Try a shorter question.")
        else:
            run_and_store_query(question.strip(), extract_sql(text), model_name)
    except (ModelError, OSError, sqlite3.Error, ValueError):
        st.error("AI generation is temporarily unavailable. The query builder and saved examples still work.")


def ask_page():
    st.header("Ask the credit data")
    model_url = setting("SQL_MODEL_BASE_URL")
    model_name = setting("SQL_MODEL_NAME")
    modes = ["Build a query", "Saved examples"]
    if model_url and model_name:
        modes.append("Ask AI")
    mode = st.segmented_control("Query mode", modes, default=modes[0], selection_mode="single")
    if mode == "Build a query":
        st.caption("Choose a cohort and a breakdown to see its account count, defaults, and weighted default rate.")
        with st.form("query_builder"):
            left, mid, right = st.columns(3)
            group = left.selectbox("Group results by", list(GROUPS), key="query_group")
            limit_band = mid.selectbox("Filter credit limit (NT$)", [ALL_LIMITS, *LIMIT_BANDS], key="query_limit")
            delay_band = right.selectbox("Filter delayed months", [ALL_DELAYS, *DELAY_BANDS], key="query_delay")
            if st.form_submit_button("Run query", type="primary"):
                run_and_store_query(f"{group} · {limit_band} · {delay_band}",
                                    cohort_sql(group, limit_band, delay_band), "SQL query builder")
    elif mode == "Saved examples":
        example = st.selectbox("Try a saved question", list(EXAMPLES))
        if st.button("Run example", type="primary"):
            run_and_store_query(example, EXAMPLES[example], "Saved example")
    elif mode == "Ask AI":
        ask_ai(model_url, model_name)

    if "last_query" in st.session_state:
        query = st.session_state.last_query
        with st.container(border=True):
            st.subheader("Query result")
            st.text(query["label"])
            st.caption(query["source"])
            if query["result"] is not None:
                answer = output_table(query["result"])
                st.download_button("Download results (CSV)", answer.to_csv(index=False),
                                   file_name="credit-risk-query.csv", mime="text/csv", on_click="ignore")
            else:
                st.warning("This SQL could not be run against the published aggregates.")
            with st.expander("View SQL", expanded=True):
                st.code(query["sql"], language="sql")


def outcome_group(question):
    raw = question["raw"] == "correct"
    semantic = question["semantic"] == "correct"
    if raw and semantic:
        return "Correct in both"
    if semantic:
        return "Fixed by views"
    if raw:
        return "Regression"
    return "Still wrong"


def audit_trial(record, review):
    st.markdown(f"**{STATUS_LABELS[record['status']]}**")
    if review:
        st.caption(f"{review['type'].capitalize()} · {review['explanation']}")
    if record["sql"]:
        st.code(record["sql"], language="sql")
    if record["actual"] is not None:
        output_table(record["actual"])
    elif record["error"]:
        with st.expander("Execution error"):
            st.code(record["error"], language="text")


def audit_page():
    st.header("AI SQL audit")
    score = get_json(AUDIT_PATH / "scoreboard.json")
    raw = score["phases"]["raw"]
    semantic = score["phases"]["semantic"]
    cards = st.columns(4)
    cards[0].metric("Raw schema", f"{raw['correct']}/{raw['total']}")
    cards[1].metric("Documented views", f"{semantic['correct']}/{semantic['total']}")
    cards[2].metric("Change in accuracy", f"+{(semantic['accuracy'] - raw['accuracy']) * 100:.0f} pp")
    cards[3].metric("Silent errors after", semantic["wrong_result"],
                    help="Queries that executed and returned a wrong result with the documented views.")
    with st.expander("Compare error counts by type"):
        st.altair_chart(error_chart(score["error_counts"]), width="stretch")
        st.caption("Each failed query has one primary error type. Both passes used the same model and questions.")

    st.subheader("Inspect a question")
    left, right = st.columns([1, 1.55])
    group = left.selectbox("Outcome", ["All questions", "Fixed by views", "Still wrong", "Regression", "Correct in both"])
    text_filter = right.text_input("Search questions", placeholder="e.g. September, delay, average")
    questions = {
        item["id"]: item for item in score["questions"]
        if (group == "All questions" or outcome_group(item) == group)
        and text_filter.strip().casefold() in f"{item['id']} {item['question']}".casefold()
    }
    if not questions:
        st.info("No questions match this filter.")
        return

    choice = st.selectbox(
        "Question", list(questions),
        format_func=lambda ident: f"{ident} · {questions[ident]['question']}",
    )
    current = questions[choice]
    raw_record = audit_rows("raw")[choice]
    semantic_record = audit_rows("semantic")[choice]
    st.markdown(f"**{current['question']}**")
    st.caption(f"{outcome_group(current)} · {raw_record['difficulty'].capitalize()} · {score['model']}")
    left, right = st.columns(2, gap="large")
    with left:
        with st.container(border=True):
            st.subheader("Raw schema")
            audit_trial(raw_record, current.get("raw_review"))
    with right:
        with st.container(border=True):
            st.subheader("Documented views")
            audit_trial(semantic_record, current.get("semantic_review"))
    with st.expander("Answer key and expected result"):
        st.code(raw_record["reference_sql"], language="sql")
        output_table(raw_record["expected"])


portfolio = get_csv("portfolio").iloc[0]
hero(portfolio)
call_tab, risk_tab, model_tab, ask_tab, audit_tab = st.tabs(
    ["Call list", "Portfolio", "Risk review", "Ask the data", "SQL audit"]
)
with call_tab:
    call_page()
with risk_tab:
    risk_dashboard(portfolio)
with model_tab:
    model_page()
with ask_tab:
    ask_page()
with audit_tab:
    audit_page()
st.divider()
st.caption(SOURCE)
