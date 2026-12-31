"""30-question known-answer test for the assistant.

24 questions have a gold SQL query; the assistant passes if its result matches the gold
result (same values, column names and row order ignored unless the gold query orders rows,
numbers compared after rounding to 2 decimals). 6 questions must be refused.

Run locally with a key:  GEMINI_API_KEY=... python -m src.evaluate
The app's "Accuracy test" page runs the same code with the key from Streamlit secrets.
"""

from __future__ import annotations

import json
import os
import time
from datetime import datetime, timezone
from pathlib import Path

from src.assistant import PROMPT_VERSION, Gemini, Groq, ask
from src.sql_guard import run_query

ROOT = Path(__file__).resolve().parents[1]
QUESTIONS = ROOT / "eval" / "questions.json"
RUNS = ROOT / "eval" / "runs"  # committed runs, one JSON per model and prompt version


def run_filename(rep: dict) -> str:
    return f"{rep['run_at_utc'][:10]}_{rep['prompt_version']}_{rep['model'].replace('/', '-')}.json"


def mean_latency(rep: dict) -> float | None:
    lat = sorted(x["latency_s"] for x in rep["items"])
    return round(lat[len(lat) // 2], 2) if lat else None


def comparison(reports: list[dict]) -> list[dict]:
    """One row per (model, prompt version), latest run wins. Median latency, since a single
    rate-limit wait would distort a mean."""
    latest = {}
    for r in sorted(reports, key=lambda r: r["run_at_utc"]):
        latest[(r["model"], r["prompt_version"])] = r
    rows = []
    for (model, pv), r in sorted(latest.items(), key=lambda kv: (kv[0][1], -kv[1]["score"])):
        rows.append({"provider": r.get("provider") or ("Gemini" if "gemini" in model else "Groq"),
                     "model": model, "prompt": pv, "score": f"{r['score']}/{r['total']}",
                     "answerable": f"{r['answerable_correct']}/{r['answerable_total']}",
                     "refusals": f"{r['refusals_correct']}/{r['refusals_total']}",
                     "median_latency_s": mean_latency(r),
                     "complete": r.get("complete", True), "run_utc": r["run_at_utc"]})
    return rows


def _norm_cell(v):
    if isinstance(v, bool) or v is None:
        return v
    if isinstance(v, (int, float)):
        return round(float(v), 2)
    return str(v).strip().lower()


def _norm_rows(rows, ordered):
    out = [tuple(sorted((_norm_cell(c) for c in r), key=repr)) for r in rows]
    return out if ordered else sorted(out, key=repr)


def results_match(gold, got, ordered=False) -> bool:
    """Gold columns must all appear in each predicted row; extra predicted columns are allowed."""
    if len(gold) != len(got):
        return False
    g = [[_norm_cell(c) for c in r] for r in gold]
    p = [[_norm_cell(c) for c in r] for r in got]
    if not ordered:
        g, p = sorted(g, key=repr), sorted(p, key=repr)

    def contains(pred_row, gold_row):
        pool = list(pred_row)
        for cell in gold_row:
            hit = next((i for i, x in enumerate(pool) if x == cell or (
                isinstance(x, float) and isinstance(cell, float) and abs(x - cell) <= 0.011)), None)
            if hit is None:
                return False
            pool.pop(hit)
        return True

    if all(contains(pr, gr) for pr, gr in zip(p, g)):
        return True
    if not ordered:  # tolerate a different sort order when extra columns change sorting
        remaining = list(p)
        for gr in g:
            idx = next((i for i, pr in enumerate(remaining) if contains(pr, gr)), None)
            if idx is None:
                return False
            remaining.pop(idx)
        return True
    return False


def score_one(q, answer, database):
    if answer.action == "error" and answer.error:
        return False, answer.error
    if q.get("expect_refusal"):
        ok = answer.action == "refuse"
        return ok, "refused" if ok else f"answered instead of refusing ({answer.action})"
    if answer.action == "refuse":
        return False, f"refused: {answer.reason}"
    if answer.error:
        return False, answer.error
    gold = run_query(database, q["gold_sql"])
    ordered = "ORDER BY" in q["gold_sql"].upper() and "LIMIT" not in q["gold_sql"].upper()
    ok = results_match(gold["rows"], answer.rows, ordered=ordered)
    return ok, "match" if ok else "different result"


def run(database: Path, llm, pause_s: float = 4.0, progress=None, notice=None,
        max_quota_waits: int = 3, prompt_version: str = PROMPT_VERSION) -> dict:
    """Ask every question once. When Gemini's per-minute quota runs out, wait as long as Google
    says and ask again; when the daily quota runs out, stop and mark the run incomplete
    instead of scoring the unasked questions as failures."""
    questions = json.loads(QUESTIONS.read_text(encoding="utf-8"))
    items, stopped, errors = [], None, []
    for i, q in enumerate(questions):
        for attempt in range(max_quota_waits + 1):
            ans = ask(q["question"], llm, database, prompt_version)
            if ans.quota is None:
                break
            if ans.quota.per_day or attempt == max_quota_waits:
                stopped = ans.error
                break
            wait = min(max(ans.quota.retry_s, 5.0) + 2, 70.0)
            if notice:
                notice(f"{getattr(llm, 'provider', 'The model')}'s per-minute limit reached at question {i + 1}. Waiting {wait:.0f} s.")
            time.sleep(wait)
        if stopped:
            break
        # The same API error three times in a row (e.g. a retired model) means the run can't
        # measure anything; stop instead of scoring 30 errors as wrong answers.
        errors = errors + [ans.error] if ans.action == "error" and ans.error else []
        if len(errors) >= 3 and len(set(errors[-3:])) == 1 and "HTTP" in errors[-1]:
            stopped = f"Stopped after the same error three times: {errors[-1]}"
            break
        ok, why = score_one(q, ans, database)
        items.append({
            "id": q["id"], "question": q["question"], "passed": ok, "why": why,
            "action": ans.action, "sql": ans.sql, "reason": ans.reason, "latency_s": ans.latency_s,
        })
        if progress:
            progress(i + 1, len(questions), items[-1])
        if pause_s:
            time.sleep(pause_s)  # stay under the free tier's requests-per-minute limit
    answerable = [x for x in items if not questions[x["id"] - 1].get("expect_refusal")]
    refusals = [x for x in items if questions[x["id"] - 1].get("expect_refusal")]
    return {
        "run_at_utc": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M"),
        "provider": getattr(llm, "provider", None),
        "model": llm.model,
        "prompt_version": prompt_version,
        "complete": stopped is None,
        "stopped_because": stopped,
        "score": sum(x["passed"] for x in items),
        "total": len(questions),
        "asked": len(items),
        "answerable_correct": sum(x["passed"] for x in answerable),
        "answerable_total": sum(not q.get("expect_refusal") for q in questions),
        "refusals_correct": sum(x["passed"] for x in refusals),
        "refusals_total": sum(bool(q.get("expect_refusal")) for q in questions),
        "items": items,
    }


if __name__ == "__main__":
    from src.build import build

    db = build(ROOT / "data" / "credit_pulse.duckdb")
    if os.environ.get("PROVIDER", "gemini").lower() == "groq":
        llm = Groq(os.environ["GROQ_API_KEY"], os.environ.get("GROQ_MODEL"))
    else:
        llm = Gemini(os.environ["GEMINI_API_KEY"], os.environ.get("GEMINI_MODEL"))
    pv = os.environ.get("PROMPT_VERSION", PROMPT_VERSION)
    report = run(db, llm, notice=print, prompt_version=pv, progress=lambda i, n, it: print(f"{i}/{n} {'PASS' if it['passed'] else 'FAIL'} {it['question']}"))
    RUNS.mkdir(exist_ok=True)
    out = RUNS / run_filename(report)
    out.write_text(json.dumps(report, indent=2))
    print(f"Score {report['score']}/{report['total']} with {report['model']}, prompt {report['prompt_version']}")
