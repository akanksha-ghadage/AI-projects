import json
from pathlib import Path

import pytest

from src.assistant import Answer, ask, parse_reply
from src.build import build
from src.evaluate import QUESTIONS, results_match, score_one
from src.sql_guard import QueryError, run_query


@pytest.fixture(scope="session")
def db(tmp_path_factory):
    return build(tmp_path_factory.mktemp("db") / "t.duckdb")


def test_no_failed_quality_checks(db):
    rows = run_query(db, "SELECT check_id, status FROM dq_results")["rows"]
    assert rows and not [r for r in rows if r[1] == "FAIL"]


def test_latest_numbers_match_rbi_release(db):
    # RBI press release for October 2026: non-food credit grew 19.3% y-o-y.
    r = run_query(db, "SELECT yoy_growth_pct FROM v_credit_latest WHERE sector_code = 'III'")["rows"][0][0]
    assert round(r, 1) == 19.3


@pytest.mark.parametrize("sql", [
    "DROP TABLE dim_sector", "SELECT 1; DELETE FROM dim_sector", "COPY dim_sector TO 'x.csv'",
    "SELECT * FROM read_csv('/etc/passwd')", "ATTACH 'x.db'", "SELECT * FROM information_schema.tables",
    "INSTALL httpfs", "PRAGMA database_list",
])
def test_guard_blocks_unsafe_sql(db, sql):
    with pytest.raises(QueryError):
        run_query(db, sql)


class GoldModel:
    """Stands in for Gemini: answers with the gold SQL or refuses, to test the scorer end to end."""
    model = "gold-stub"

    def __init__(self):
        self.by_q = {q["question"]: q for q in json.loads(QUESTIONS.read_text())}

    def generate(self, prompt):
        question = prompt.rsplit("<<<", 1)[1].rsplit(">>>", 1)[0]
        q = self.by_q[question]
        if q.get("expect_refusal"):
            return json.dumps({"action": "refuse", "reason": "not in data"})
        return json.dumps({"action": "sql", "sql": q["gold_sql"], "note": "gold"})


def test_gold_answers_score_30_of_30(db):
    llm = GoldModel()
    passed = 0
    for q in json.loads(QUESTIONS.read_text()):
        ok, _ = score_one(q, ask(q["question"], llm, db), db)
        passed += ok
    assert passed == 30


def test_scorer_rejects_wrong_answer(db):
    q = {"question": "x", "gold_sql": "SELECT outstanding_cr FROM v_credit_latest WHERE sector_code = 'I'"}
    wrong = Answer(question="x", action="sql", sql="", rows=[[1]], columns=["a"])
    assert not score_one(q, wrong, db)[0]
    assert results_match([[1.234]], [["Total", 1.23]])


def test_parse_reply_handles_fenced_json():
    assert parse_reply('```json\n{"action": "refuse", "reason": "no"}\n```')["action"] == "refuse"
