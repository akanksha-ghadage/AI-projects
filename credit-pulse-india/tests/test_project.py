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
        self.by_q = {q["question"]: q for q in json.loads(QUESTIONS.read_text(encoding="utf-8"))}

    def generate(self, prompt):
        question = prompt.rsplit("<<<", 1)[1].rsplit(">>>", 1)[0]
        q = self.by_q[question]
        if q.get("expect_refusal"):
            return json.dumps({"action": "refuse", "reason": "not in data"})
        return json.dumps({"action": "sql", "sql": q["gold_sql"], "note": "gold"})


def test_gold_answers_score_30_of_30(db):
    llm = GoldModel()
    passed = 0
    for q in json.loads(QUESTIONS.read_text(encoding="utf-8")):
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


def test_quota_info_reads_google_429_body():
    from src.assistant import _quota_info

    body = json.dumps({"error": {"code": 429, "details": [
        {"@type": "type.googleapis.com/google.rpc.QuotaFailure",
         "violations": [{"quotaId": "GenerateRequestsPerDayPerProjectPerModel-FreeTier"}]},
        {"@type": "type.googleapis.com/google.rpc.RetryInfo", "retryDelay": "41s"}]}}).encode()
    assert _quota_info(body) == (41.0, True)
    assert _quota_info(b"not json") == (60.0, False)


def test_eval_waits_on_minute_quota_and_stops_on_daily_quota(db, monkeypatch):
    import src.evaluate as ev
    from src.assistant import QuotaError

    monkeypatch.setattr(ev.time, "sleep", lambda s: None)

    class Flaky(GoldModel):
        def __init__(self, fail_at):
            super().__init__()
            self.calls, self.fail_at = 0, fail_at

        def generate(self, prompt):
            self.calls += 1
            kind = self.fail_at.get(self.calls)
            if kind:
                raise QuotaError("quota", retry_s=1, per_day=kind == "day")
            return super().generate(prompt)

    notes = []
    rep = ev.run(db, Flaky({2: "minute"}), pause_s=0, notice=notes.append)
    assert rep["complete"] and rep["score"] == 30 and len(notes) == 1

    rep = ev.run(db, Flaky({4: "day"}), pause_s=0)
    assert not rep["complete"] and rep["asked"] == 3 and rep["score"] == 3


def test_prompt_v2_adds_sector_code_rule_and_keeps_v1():
    from src.assistant import PROMPTS, build_prompt

    assert "sector_code" in PROMPTS["v2"] and PROMPTS["v2"].startswith(PROMPTS["v1"])
    assert "never with sector_name" in build_prompt("x", "v2")
    assert "never with sector_name" not in build_prompt("x", "v1")


def test_comparison_table_keeps_latest_run_per_model_and_prompt():
    from src.evaluate import comparison

    def rep(model, pv, when, score):
        return {"model": model, "prompt_version": pv, "run_at_utc": when, "score": score, "total": 30,
                "answerable_correct": score, "answerable_total": 24, "refusals_correct": 0,
                "refusals_total": 6, "items": [{"latency_s": 1.0}, {"latency_s": 3.0}, {"latency_s": 2.0}]}

    rows = comparison([rep("gemini-x", "v1", "2026-12-08 10:00", 20), rep("gemini-x", "v1", "2026-12-08 11:00", 28),
                       rep("llama-3.3-70b-versatile", "v2", "2026-12-08 12:00", 27)])
    assert [(r["model"], r["score"]) for r in rows] == [("gemini-x", "28/30"), ("llama-3.3-70b-versatile", "27/30")]
    assert rows[1]["provider"] == "Groq" and rows[0]["median_latency_s"] == 2.0


def test_groq_client_sends_json_mode(monkeypatch):
    import src.assistant as a

    sent = {}

    def fake_send(self, payload):
        sent.update(payload)
        return {"choices": [{"message": {"content": '{"action": "refuse", "reason": "no"}'}}]}

    monkeypatch.setattr(a.Groq, "_send", fake_send)
    out = a.Groq("k").generate("prompt")
    assert parse_reply(out)["action"] == "refuse"
    assert sent["response_format"] == {"type": "json_object"} and sent["model"] == a.GROQ_DEFAULT_MODEL
    a.Groq.working_model = None


def _toy_index():
    from src.rag import Index

    def c(doc, page, text):
        return {"doc_id": doc, "title": doc, "issued": "2025-01-01", "url": f"https://x/{doc}.pdf",
                "page": page, "text": text}

    return Index([c("IRACP", 4, "A non-performing asset is a loan where interest or principal remains overdue for more than 90 days."),
                  c("IRACP", 9, "Standard assets attract a general provision of 0.40 percent."),
                  c("Gold", 3, "The loan to value ratio for gold loans up to Rs 2.5 lakh shall not exceed 85 percent.")])


class _Reply:
    model = "stub"

    def __init__(self, obj):
        self.obj = obj

    def generate(self, prompt):
        return json.dumps(self.obj)


def test_rag_search_finds_the_right_page():
    hits = _toy_index().search("when does a loan become non-performing overdue days")
    assert (hits[0][1]["doc_id"], hits[0][1]["page"]) == ("IRACP", 4)


def test_rag_keeps_only_valid_citations_and_skips_api_when_nothing_matches():
    from src.rag import answer

    idx = _toy_index()
    ok = answer("loan to value gold loans", _Reply({"action": "answer", "answer": "Up to 85% [1]. [7]", "citations": [1, 7]}), idx, min_score=0)
    assert ok.action == "answer" and [c["page"] for c in ok.citations] == [3]
    uncited = answer("loan to value gold loans", _Reply({"action": "answer", "answer": "85%.", "citations": []}), idx, min_score=0)
    assert uncited.action == "error"

    class Boom:
        def generate(self, prompt):
            raise AssertionError("should not call the model")

    assert answer("repo rate cricket score", Boom(), idx).action == "not_found"


def test_rag_retrieval_finds_the_checked_page_for_every_question():
    from src.rag import Index, retrieval_eval

    scores = retrieval_eval(Index.load())
    assert scores["hit@5"] == "10/10" and scores["hit@1"] == "10/10"


def test_groq_switches_model_when_default_is_retired(monkeypatch):
    import io
    from urllib.error import HTTPError

    import src.assistant as a

    monkeypatch.setattr(a.Groq, "working_model", None)
    tried = []

    def fake_send(self, payload):
        tried.append(payload["model"])
        if payload["model"] != "qwen/qwen3-32b":
            raise HTTPError("u", 404, "not found", {}, io.BytesIO(b'{"error":{"code":"model_not_found"}}'))
        return {"choices": [{"message": {"content": '{"action": "refuse", "reason": "no"}'}}]}

    monkeypatch.setattr(a.Groq, "_send", fake_send)
    monkeypatch.setattr(a.Groq, "_list_models", lambda self: ["whisper-large-v3", "qwen/qwen3-32b", "llama-guard-4-12b"])
    g = a.Groq("k")
    assert parse_reply(g.generate("p"))["action"] == "refuse"
    assert g.model == "qwen/qwen3-32b" and a.Groq.working_model == "qwen/qwen3-32b"
    assert a.rank_groq_models(["llama-3.1-8b-instant", "openai/gpt-oss-120b", "whisper-large-v3"]) == \
        ["openai/gpt-oss-120b", "llama-3.1-8b-instant"]


def test_eval_stops_on_repeated_api_error(db, monkeypatch):
    import src.evaluate as ev
    from src.assistant import AssistantError

    monkeypatch.setattr(ev.time, "sleep", lambda s: None)

    class Dead:
        model = "gone"

        def generate(self, prompt):
            raise AssistantError("Groq returned HTTP 404. Try again in a minute.")

    rep = ev.run(db, Dead(), pause_s=0)
    assert not rep["complete"] and rep["asked"] == 2 and "HTTP 404" in rep["stopped_because"]


def _fx_frame(moves, start=90.0, currency="USD"):
    import pandas as pd

    dates = pd.bdate_range("2026-01-01", periods=len(moves) + 1)
    vals = [start]
    for m in moves:
        vals.append(vals[-1] * (1 + m / 100))
    return pd.DataFrame({"date": dates.strftime("%Y-%m-%d"), "currency": currency, "inr_per_unit": vals})


def test_fx_flags_a_big_move_after_a_calm_spell_but_not_a_tiny_one():
    from src.fx import detect

    calm = [0.05 if i % 2 else -0.04 for i in range(80)]
    big = detect(_fx_frame(calm + [1.2])).iloc[-1]
    tiny = detect(_fx_frame(calm + [0.29])).iloc[-1]
    assert big["level"] == "alert" and big["z"] > 4
    assert tiny["z"] > 4 and tiny["level"] == "normal"  # statistically odd but too small to matter


def test_fx_checks_report_a_stale_feed_and_summary_says_so():
    from datetime import date

    from src.fx import checks, detect, summary

    df = _fx_frame([0.05, -0.04] * 40)
    last = df["date"].max()
    dq = checks(df, date.fromisoformat(last) + __import__("datetime").timedelta(days=10))
    assert {c["id"]: c["status"] for c in dq}["F01"] == "WARN"
    text, alert = summary(detect(df), dq, date.today())
    assert "Data is stale" in text and alert is False


def test_fx_saved_history_passes_hard_checks():
    from datetime import date

    import pandas as pd

    from src.fx import RATES, checks

    dq = checks(pd.read_csv(RATES), date.today())
    assert not [c for c in dq if c["status"] == "FAIL"]


class _FakeLLM:
    provider, model = "Fake", "fake-1"

    def __init__(self, reply):
        self.reply = reply

    def generate(self, prompt):
        assert "[F1]" in prompt
        return self.reply


def test_weekly_brief_drops_bullets_with_invented_numbers(db):
    from src.weekly import facts, write

    fl = facts(db)
    growth = fl[0]["text"].split("up ")[1].split("%")[0]
    reply = json.dumps({"headline": "Credit keeps growing", "bullets": [
        f"Bank credit grew {growth}% year on year [F1].",
        "Gold loans slowed but still grew fast [F4].",
        "Credit will grow 25% next year [F1].",          # invented number
        "NBFC lending rose sharply.",                     # no citation
    ]})
    b = write(fl, _FakeLLM(reply))
    assert b.written_by == "fake-1"
    assert [x["facts"] for x in b.bullets] == [["F1"], ["F4"]]
    assert {d["why"] for d in b.dropped} == {"number 25 is not in the cited facts", "cites no fact"}


def test_weekly_brief_falls_back_to_facts_without_ai(db):
    from src.weekly import facts, to_markdown, write

    fl = facts(db)
    b = write(fl, None)
    assert b.written_by == "template" and len(b.bullets) >= 3
    assert all(x["text"] in {f["text"] for f in fl} for x in b.bullets)
    assert "## Facts" in to_markdown(b)


def test_fsr_sector_npas_match_printed_chart_values(db):
    rows = run_query(db, """SELECT category, bank_group, gnpa_ratio_pct, value_source FROM fact_npa_fsr
                            WHERE half_year = 'Mar-26' AND category IN ('Agriculture', 'Credit card receivables')
                            ORDER BY 1, 2""")["rows"]
    got = {(r[0], r[1]): (r[2], r[3]) for r in rows}
    # FSR June 2026, Chart 2.3: agriculture 5.1%; credit cards at public sector banks 13.5%.
    assert got[("Agriculture", "All SCBs")] == (5.1, "printed")
    assert got[("Credit card receivables", "PSBs")] == (13.5, "printed")
    n = run_query(db, "SELECT COUNT(DISTINCT half_year) FROM fact_npa_fsr WHERE breakdown = 'Broad sector'")["rows"][0][0]
    assert n == 5  # Mar-24 to Mar-26


def test_fsr_prefers_printed_value_unless_rbi_revised_it():
    from src.build import choose_fsr

    def row(report, value, source):
        return dict(report=report, panel="sector", category="Industry", bank_group="All SCBs", period="Sep-25",
                    gnpa_ratio_pct=value, source=source)

    close = choose_fsr([row("FSR June 2026", 1.95, "bar"), row("FSR December 2025", 1.9, "label")])
    assert close[0][5:7] == (1.9, "printed")
    revised = choose_fsr([row("FSR June 2026", 1.9, "bar"), row("FSR December 2025", 0.0, "label")])
    assert revised[0][5:7] == (1.9, "read from chart bar")


# ---------------------------------------------------------------- Power BI project

PBI = Path(__file__).resolve().parents[1] / "powerbi"


def _tmdl_model():
    """Tables -> columns, the measure names, and each table's CSV path, read back from the TMDL files."""
    import re

    columns, measures, sources = {}, set(), {}
    for f in (PBI / "CreditPulse.SemanticModel" / "definition" / "tables").glob("*.tmdl"):
        text = f.read_text(encoding="utf-8")
        table = re.search(r"^table (\S+)", text, re.M).group(1)
        columns[table] = set(re.findall(r"^\tcolumn (\S+)", text, re.M))
        measures |= set(re.findall(r"^\tmeasure '([^']+)'", text, re.M))
        m = re.search(r'BaseUrl & "([^"]+)"', text)
        if m:
            sources[table] = m.group(1)
    return columns, measures, sources


def test_powerbi_csvs_match_the_model():
    import csv

    columns, _, sources = _tmdl_model()
    root = Path(__file__).resolve().parents[1]
    assert len(sources) == 8
    for table, rel in sources.items():
        with open(root / rel, newline="") as fh:
            header = set(next(csv.reader(fh)))
        model_cols = columns[table] - {"month_start"} if table.startswith("fact_fx") else columns[table]
        assert model_cols <= header, (table, model_cols - header)


def test_powerbi_visuals_and_dax_use_real_fields():
    import re

    columns, measures, _ = _tmdl_model()
    used = 0
    for f in (PBI / "CreditPulse.Report" / "definition" / "pages").rglob("visual.json"):
        for m in re.finditer(r'"(Column|Measure)": \{\s*"Expression": \{\s*"SourceRef": \{\s*"Entity": "([^"]+)"\s*\}\s*\},\s*"Property": "([^"]+)"',
                             f.read_text(encoding="utf-8")):
            kind, entity, prop = m.groups()
            assert (prop in measures) if kind == "Measure" else (prop in columns.get(entity, ())), (f.parent.name, entity, prop)
            used += 1
    assert used >= 30
    dax = (PBI / "CreditPulse.SemanticModel" / "definition" / "tables" / "Measures.tmdl").read_text(encoding="utf-8")
    dax = dax.split("\tcolumn Value")[0]
    for table, col in re.findall(r"\b(\w+)\[(\w+)\]", dax):
        assert col in columns[table], (table, col)
    for ref in re.findall(r"(?<![\w\]])\[([^\]]+)\]", dax):
        assert ref in measures, ref
    rel = (PBI / "CreditPulse.SemanticModel" / "definition" / "relationships.tmdl").read_text(encoding="utf-8")
    for table, col in re.findall(r"Column: (\w+)\.(\w+)", rel):
        assert col in columns[table], (table, col)


def test_powerbi_keys_join_and_measures_match_the_database(db):
    import pandas as pd

    data = PBI / "data"
    sector = pd.read_csv(data / "dim_sector.csv", dtype=str)
    credit = pd.read_csv(data / "fact_credit_monthly.csv", dtype={"sector_code": str})
    npa = pd.read_csv(data / "fact_npa_bank_group.csv")
    banks = pd.read_csv(data / "dim_bank_group.csv")
    assert sector.sector_code.is_unique and set(credit.sector_code) <= set(sector.sector_code)
    assert set(npa.bank_group) <= set(banks.bank_group)
    # "Gross NPA Ratio %" divides sums; it must give back the ratio RBI prints for each row
    expected = run_query(db, "SELECT bank_group, year_end_march, gnpa_ratio_pct FROM fact_npa_bank_group")["rows"]
    got = npa.set_index(["bank_group", "year_end_march"])
    for bank, year, pct in expected:
        if pct is not None:
            r = got.loc[(bank, year)]
            assert abs(100 * r.gross_npa_cr / r.gross_advances_cr - pct) < 0.06, (bank, year)
    # "Bank Credit Growth, Latest %" for code I
    last = credit[(credit.month_start == credit.month_start.max()) & (credit.sector_code == "I")].iloc[0]
    growth = run_query(db, f"SELECT yoy_growth_pct FROM fact_credit_monthly WHERE sector_code = 'I' "
                           f"AND data_month = '{last.month_start}'")["rows"][0][0]
    assert abs(100 * (last.outstanding_cr / last.year_ago_outstanding_cr - 1) - growth) < 0.05
