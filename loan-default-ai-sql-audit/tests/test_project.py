import json
from zipfile import ZipFile

import pandas as pd
import pytest
from streamlit.testing.v1 import AppTest

from src.audit import AUDIT, RELATIONS as AUDIT_RELATIONS, same_result
from src.explorer import cohort_sql, cohort_totals, review_totals, select_cohorts
from src.public_demo import RELATIONS, build_aggregate_db, reserve_question
from src.query import QueryError, run_query
from src.score_audit import score
from src.settings import DATABASE, REPORTS, ROOT


def test_audit_artifacts_reconcile():
    run = REPORTS / "audit"
    reviews = json.loads((AUDIT / "reviews.json").read_text())
    assert score(run, reviews) == json.loads((run / "scoreboard.json").read_text())
    for phase in AUDIT_RELATIONS:
        records = [json.loads(line) for line in (run / f"{phase}.jsonl").read_text().splitlines()]
        for item in records:
            if item["actual"] is not None:
                assert same_result(item["expected"], item["actual"]) == (item["status"] == "correct")


def test_result_comparison_preserves_counts_and_column_order():
    reference = {"columns": ["month", "accounts", "share"], "rows": [["April", 30000, 0.1026333]]}
    assert same_result(reference, {"columns": ["x", "y", "z"], "rows": [["april", 30000, 0.1026]]})
    assert not same_result(reference, {"columns": ["x", "y", "z"], "rows": [["April", 30001, 0.1026]]})
    assert not same_result(reference, {"columns": ["x", "y", "z"], "rows": [["April", 0.1026, 30000]]})


def test_public_db_uses_aggregates_and_query_cap(tmp_path):
    database = tmp_path / "public.duckdb"
    build_aggregate_db(database)
    answer = run_query(database, "SELECT accounts, defaults, default_rate FROM demo.portfolio", RELATIONS)
    assert answer["rows"] == [[30000, 6636, 0.2212]]
    with pytest.raises(QueryError, match="outside"):
        run_query(database, "SELECT account_id FROM raw.accounts", RELATIONS)
    with pytest.raises(QueryError, match="Only one SELECT"):
        run_query(database, "UPDATE demo.portfolio SET accounts = 0", RELATIONS)
    with pytest.raises(QueryError, match="exceeds"):
        run_query(database, "SELECT segment FROM demo.segments", RELATIONS, cap=1)


def test_quota_survives_reopening_and_resets_by_utc_day(tmp_path):
    path = tmp_path / "quota.sqlite"
    assert reserve_question(path, 2, 3, now=0) is None
    assert "wait" in reserve_question(path, 2, 3, now=1)
    assert reserve_question(path, 2, 3, now=3) is None
    assert "daily" in reserve_question(path, 2, 3, now=10)
    assert reserve_question(path, 2, 3, now=86400) is None


def test_power_bi_facts_reconcile():
    data = ROOT / "power_bi" / "data"
    cohorts = pd.read_csv(data / "FactCohort.csv")
    assert tuple(cohorts[["Accounts", "Defaults"]].sum()) == (30000, 6636)
    assert not cohorts.duplicated(["LimitBandID", "DelayBandID"]).any()
    holdout = pd.read_csv(data / "FactRiskDecile.csv")
    assert tuple(holdout[["Accounts", "Defaults"]].sum()) == (7500, 1659)
    assert holdout.loc[holdout["RiskDecileID"] == 1, "Defaults"].item() == 466


def test_benchmark_reference_against_duckdb():
    if not DATABASE.exists():
        pytest.skip("Build the DuckDB file with python -m src.load first.")
    questions = json.loads((AUDIT / "questions.json").read_text())
    key = json.loads((REPORTS / "audit" / "answer_key.json").read_text())
    for item in questions:
        actual = run_query(DATABASE, item["reference_sql"], AUDIT_RELATIONS["raw"])
        assert same_result(key[item["id"]], actual), item["id"]


def test_raw_workbook_independently_reproduces_key_numbers():
    archive = ROOT / "data" / "uci-350.zip"
    if not archive.exists():
        pytest.skip("Use the default loader or put the official UCI archive in data/ first.")
    with ZipFile(archive) as zipped:
        book = next(name for name in zipped.namelist() if name.endswith(".xls"))
        with zipped.open(book) as handle:
            data = pd.read_excel(handle, header=1)
    codes = data[["PAY_0", "PAY_2", "PAY_3", "PAY_4", "PAY_5", "PAY_6"]]
    bills = data[[f"BILL_AMT{number}" for number in range(1, 7)]]
    delays = (codes > 0).sum(axis=1)
    defaulted = data["default payment next month"] == 1
    expected = json.loads((REPORTS / "audit" / "answer_key.json").read_text())
    assert data.shape[0] == expected["Q02"]["rows"][0][0]
    assert defaulted.sum() == expected["Q02"]["rows"][0][1]
    assert delays[defaulted].mean() == pytest.approx(expected["Q10"]["rows"][0][0])
    assert bills.where(bills > 0).stack().mean() == pytest.approx(expected["Q19"]["rows"][0][0])
    first_delay = (codes["PAY_0"] > 0) & (codes.iloc[:, 1:] <= 0).all(axis=1)
    assert first_delay.sum() == expected["Q24"]["rows"][0][0]


def test_cohort_filter_and_query_builder_agree(tmp_path):
    cohorts = pd.read_csv(REPORTS / "data" / "limit_delay.csv")
    selected = select_cohorts(cohorts, "Under 50k", "3+ months")
    accounts, defaults, rate = cohort_totals(selected)
    assert (accounts, defaults) == (1209, 739)
    assert rate == pytest.approx(739 / 1209)
    database = tmp_path / "aggregate.duckdb"
    build_aggregate_db(database)
    total = run_query(database, cohort_sql("Overall"), RELATIONS)
    assert total["rows"] == [[30000, 6636, 0.2212]]
    breakdown = run_query(database, cohort_sql("Credit limit", delay_band="3+ months"), RELATIONS)
    assert breakdown["rows"][0] == ["Under 50k", accounts, defaults, rate]
    with pytest.raises(ValueError, match="Unknown delay_band"):
        cohort_sql("Overall", delay_band="unsupported")


def test_review_queue_reconciles_holdout():
    scores = pd.read_csv(REPORTS / "data" / "deciles.csv")
    accounts, defaults, rate, capture = review_totals(scores, 30)
    assert (accounts, defaults) == (2250, 996)
    assert rate == pytest.approx(996 / 2250)
    assert capture == pytest.approx(996 / 1659)
    assert review_totals(scores, 100)[-1] == 1.0


def test_streamlit_interactions(monkeypatch):
    monkeypatch.setenv("SQL_MODEL_BASE_URL", "")
    monkeypatch.setenv("SQL_MODEL_NAME", "")
    at = AppTest.from_file(str(ROOT / "app" / "streamlit_app.py")).run(timeout=25)
    assert not at.exception
    assert {"30,000", "8/30", "20/30"} <= {metric.value for metric in at.metric}

    at.selectbox(key="cohort_limit").select("Under 50k")
    at.selectbox(key="cohort_delay").select("3+ months").run(timeout=15)
    assert not at.exception
    assert {"1,209", "739", "61.12%"} <= {metric.value for metric in at.metric}

    next(button for button in at.button if button.label == "Reset filters").click()
    at.slider(key="review_share").set_value(30).run(timeout=15)
    assert not at.exception
    assert {"30,000", "2,250", "996 of 1,659"} <= {metric.value for metric in at.metric}

    at.selectbox(key="query_group").select("Credit limit")
    at.selectbox(key="query_delay").select("3+ months")
    next(button for button in at.button if button.label == "Run query").click().run(timeout=15)
    assert not at.exception
    assert any("GROUP BY limit_band" in element.value for element in at.code)
    assert any("Under 50k" in frame.value.to_string() and "0.611249" in frame.value.to_string()
               for frame in at.dataframe if isinstance(frame.value, pd.DataFrame))

    next(control for control in at.selectbox if control.label == "Outcome").select("Regression").run(timeout=15)
    assert not at.exception
    assert next(control for control in at.selectbox if control.label == "Question").value == "Q19"
