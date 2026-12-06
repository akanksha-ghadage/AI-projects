"""Combine human-readable failure review with a complete pair of audit runs."""

import argparse
from collections import Counter
import json
from pathlib import Path

from .audit import AUDIT, RELATIONS


def score(run_directory, reviews):
    metadata = json.loads((run_directory / "metadata.json").read_text())
    questions = json.loads((AUDIT / "questions.json").read_text())
    ids = [question["id"] for question in questions]
    if len(ids) != 30 or len(set(ids)) != 30:
        raise ValueError("The answer key must contain 30 distinct questions.")
    summaries = {}
    combined = {item["id"]: {"id": item["id"], "question": item["question"]} for item in questions}
    counts = {}
    for phase in RELATIONS:
        rows = [json.loads(line) for line in (run_directory / f"{phase}.jsonl").read_text().splitlines()]
        if [row["id"] for row in rows] != ids:
            raise ValueError(f"{phase} run is missing questions or out of order.")
        failures = {row["id"] for row in rows if row["status"] != "correct"}
        if set(reviews[phase]) != failures:
            raise ValueError(f"Review must cover every failed {phase} query exactly once.")
        results = Counter(row["status"] for row in rows)
        summaries[phase] = {
            "correct": results["correct"], "total": len(rows),
            "accuracy": results["correct"] / len(rows), "wrong_result": results["wrong_result"],
            "query_error": results["query_error"], "model_error": results["model_error"],
        }
        counts[phase] = Counter(value[0] for value in reviews[phase].values())
        for row in rows:
            entry = combined[row["id"]]
            entry[phase] = row["status"]
            if row["id"] in failures:
                category, explanation = reviews[phase][row["id"]]
                entry[f"{phase}_review"] = {"type": category, "explanation": explanation}
    return {
        "model": metadata["model"], "run_started_utc": metadata["started_utc"],
        "phases": summaries,
        "error_counts": {
            error: {phase: count[error] for phase, count in counts.items()}
            for error in sorted(set.union(*(set(count) for count in counts.values())))
        },
        "questions": list(combined.values()),
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run", type=Path, required=True)
    parser.add_argument("--reviews", type=Path, required=True)
    args = parser.parse_args()
    result = score(args.run, json.loads(args.reviews.read_text()))
    (args.run / "scoreboard.json").write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n")
    for phase, phase_result in result["phases"].items():
        print(f"{phase}: {phase_result['correct']}/{phase_result['total']} ({phase_result['accuracy']:.1%})")
    print(json.dumps(result["error_counts"], indent=2))
