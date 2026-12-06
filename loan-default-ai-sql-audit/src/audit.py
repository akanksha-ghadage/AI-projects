"""Run paired text-to-SQL trials and save the complete execution record."""

import argparse
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from hashlib import sha256
import json
import math
import os
from pathlib import Path

from .llm import Model, ModelError, SYSTEM_PROMPT, extract_sql
from .query import QueryError, run_query
from .settings import DATABASE, REPORTS, ROOT

AUDIT = ROOT / "audit"
RELATIONS = {
    "raw": {f"raw.{name}" for name in ("accounts", "outcomes", "bills", "payments", "positive_delays")},
    "semantic": {f"analytics.{name}" for name in ("account_features", "account_month_activity", "monthly_portfolio")},
}


def same_cell(expected, actual):
    if type(expected) is int or type(expected) is bool:
        return isinstance(actual, (int, float)) and actual == expected
    if type(expected) is float:
        return isinstance(actual, (int, float)) and math.isclose(
            expected, actual, rel_tol=1e-9, abs_tol=0.0000500001 if abs(expected) <= 1 else 0.00500001
        )
    if isinstance(expected, str) and isinstance(actual, str):
        return expected.casefold() == actual.casefold()
    return expected == actual


def same_result(expected, actual):
    if len(expected["columns"]) != len(actual["columns"]) or len(expected["rows"]) != len(actual["rows"]):
        return False
    remaining = actual["rows"].copy()
    for row in expected["rows"]:
        for index, candidate in enumerate(remaining):
            if all(same_cell(left, right) for left, right in zip(row, candidate, strict=True)):
                remaining.pop(index)
                break
        else:
            return False
    return True


def one_trial(database, model, schema, phase, question, reference):
    item = {
        "id": question["id"], "difficulty": question["difficulty"],
        "intended_trap": question["intended_trap"], "question": question["question"],
        "reference_sql": question["reference_sql"], "expected": reference,
        "model_response": None, "sql": None, "actual": None, "status": "model_error", "error": None,
    }
    try:
        raw, finish = model.generate(schema, question["question"])
        item["model_response"] = raw
        item["finish_reason"] = finish
        item["sql"] = extract_sql(raw)
    except ModelError as exc:
        item["error"] = str(exc)
        return item
    try:
        actual = run_query(database, item["sql"], RELATIONS[phase])
        item["actual"] = actual
        item["status"] = "correct" if same_result(reference, actual) else "wrong_result"
    except QueryError as exc:
        item["status"] = "query_error"
        item["error"] = str(exc)
    return item


def run(database, output, model, workers, backend, model_revision):
    output.mkdir(parents=True)
    questions_bytes = (AUDIT / "questions.json").read_bytes()
    questions = json.loads(questions_bytes)
    schemas = {phase: (AUDIT / f"{phase}_schema.txt").read_text().strip() for phase in RELATIONS}
    references = {
        question["id"]: run_query(database, question["reference_sql"], RELATIONS["raw"])
        for question in questions
    }
    (output / "answer_key.json").write_text(json.dumps(references, ensure_ascii=False, indent=2) + "\n")
    metadata = {
        "started_utc": datetime.now(timezone.utc).isoformat(), "model": model.name,
        "backend": backend, "model_revision": model_revision, "temperature": 0,
        "max_output_tokens": 650, "system_prompt": SYSTEM_PROMPT,
        "questions_sha256": sha256(questions_bytes).hexdigest(),
        "schema_sha256": {phase: sha256(schema.encode()).hexdigest() for phase, schema in schemas.items()},
        "data_source_sha256": json.loads((REPORTS / "grain_checks.json").read_text())["source_zip_sha256"],
    }
    (output / "metadata.json").write_text(json.dumps(metadata, indent=2) + "\n")
    with ThreadPoolExecutor(max_workers=workers) as executor:
        for phase, schema in schemas.items():
            futures = [
                executor.submit(one_trial, database, model, schema, phase, question, references[question["id"]])
                for question in questions
            ]
            with (output / f"{phase}.jsonl").open("w") as log:
                for future in futures:
                    item = future.result()
                    log.write(json.dumps(item, ensure_ascii=False) + "\n")
                    log.flush()
                    print(f"{phase:>8} {item['id']} {item['status']}", flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", type=Path, default=DATABASE)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--workers", type=int, default=1, choices=[1, 2, 3, 4])
    parser.add_argument("--backend", required=True)
    parser.add_argument("--model-revision", required=True)
    args = parser.parse_args()
    model = Model(
        os.environ["SQL_MODEL_BASE_URL"],
        os.environ["SQL_MODEL_NAME"],
        os.environ.get("SQL_MODEL_API_KEY", ""),
    )
    run(args.db, args.out, model, args.workers, args.backend, args.model_revision)
