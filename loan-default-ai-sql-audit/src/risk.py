"""Summarize the portfolio in SQL and fit a held-out logistic regression."""

import argparse
import json
from pathlib import Path

import duckdb
import numpy as np
import pandas as pd
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import average_precision_score, brier_score_loss, roc_auc_score
from sklearn.model_selection import train_test_split
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

from .settings import DATABASE, DATA, DELAY_BANDS, LIMIT_BANDS, REPORTS

SEED = 42
FEATURES = [
    "log_credit_limit", "september_bill_to_limit", "september_payment_to_limit",
    "six_month_paid_to_limit", "delayed_months", "max_delay_code", "september_delayed",
]
SEGMENT_DEFINITIONS = [
    ("Credit limit", "limit_band", LIMIT_BANDS),
    ("Delayed months", "delay_band", DELAY_BANDS),
    ("September status", "CASE WHEN september_delayed THEN 'Positive delay' ELSE 'No positive delay' END",
     ["No positive delay", "Positive delay"]),
    ("April–August history",
     "CASE WHEN apr_aug_delayed_months > 0 THEN 'Prior positive delay' ELSE 'No prior positive delay' END",
     ["No prior positive delay", "Prior positive delay"]),
    ("September bill", "september_bill_sign", ["Negative", "Zero", "Positive"]),
]


def wilson_interval(events, total):
    proportion = events / total
    z = 1.959963984540054
    denominator = 1 + z ** 2 / total
    center = (proportion + z ** 2 / (2 * total)) / denominator
    radius = z * np.sqrt(proportion * (1 - proportion) / total + z ** 2 / (4 * total ** 2))
    return center - radius / denominator, center + radius / denominator


def portfolio_outputs(conn, output):
    conn.execute("""
        SELECT count(*) AS accounts, sum(default_next_month)::BIGINT AS defaults,
               avg(default_next_month) AS default_rate
        FROM analytics.account_features
    """).df().to_csv(output / "portfolio.csv", index=False)

    segments = []
    for category, field, order in SEGMENT_DEFINITIONS:
        frame = conn.execute(f"""
            SELECT {field} AS segment, count(*) AS accounts,
                   sum(default_next_month)::BIGINT AS defaults, avg(default_next_month) AS default_rate
            FROM analytics.account_features GROUP BY 1
        """).df().set_index("segment").loc[order].reset_index()
        frame["segment_type"] = category
        frame["sort_order"] = range(1, len(frame) + 1)
        frame["lower_95"], frame["upper_95"] = wilson_interval(frame["defaults"], frame["accounts"])
        segments.append(frame)
    pd.concat(segments, ignore_index=True).to_csv(output / "segments.csv", index=False)

    conn.execute("""
        SELECT *, delayed_account_months::DOUBLE / account_months AS delay_rate
        FROM analytics.monthly_portfolio ORDER BY activity_month
    """).df().astype({"total_bill_ntd": "int64", "total_paid_ntd": "int64",
                       "total_positive_bills_ntd": "int64"}).to_csv(output / "monthly_portfolio.csv", index=False)

    conn.execute("""
        SELECT limit_band, delay_band, count(*) AS accounts,
               sum(default_next_month)::BIGINT AS defaults, avg(default_next_month) AS default_rate
        FROM analytics.account_features GROUP BY 1, 2 ORDER BY 1, 2
    """).df().to_csv(output / "limit_delay.csv", index=False)


def model_outputs(conn, output, local):
    data = conn.execute("""
        SELECT account_id, default_next_month, limit_band, delay_band,
            ln(credit_limit_ntd) AS log_credit_limit,
            september_bill_ntd::DOUBLE / credit_limit_ntd AS september_bill_to_limit,
            september_payment_ntd::DOUBLE / credit_limit_ntd AS september_payment_to_limit,
            total_paid_ntd::DOUBLE / credit_limit_ntd AS six_month_paid_to_limit,
            delayed_months, max_delay_code, september_delayed::INTEGER AS september_delayed
        FROM analytics.account_features ORDER BY account_id
    """).df()
    train, holdout = train_test_split(
        data, test_size=0.25, stratify=data["default_next_month"], random_state=SEED
    )
    model = make_pipeline(StandardScaler(), LogisticRegression(max_iter=1000, random_state=SEED))
    model.fit(train[FEATURES], train["default_next_month"])
    scores = holdout[["account_id", "default_next_month", "limit_band", "delay_band"]].copy()
    scores["predicted_probability"] = model.predict_proba(holdout[FEATURES])[:, 1]
    scores = scores.sort_values(["predicted_probability", "account_id"], ascending=[False, True])
    scores["decile"] = np.arange(len(scores)) * 10 // len(scores) + 1
    deciles = scores.groupby("decile", as_index=False).agg(
        accounts=("account_id", "size"), defaults=("default_next_month", "sum"),
        expected_defaults=("predicted_probability", "sum"),
        average_prediction=("predicted_probability", "mean"),
    )
    deciles["observed_default_rate"] = deciles["defaults"] / deciles["accounts"]
    y = scores["default_next_month"]
    probabilities = scores["predicted_probability"]
    base_rate = y.mean()
    deciles["lift"] = deciles["observed_default_rate"] / base_rate
    deciles["cumulative_default_capture"] = deciles["defaults"].cumsum() / y.sum()
    deciles.to_csv(output / "deciles.csv", index=False)
    local.mkdir(parents=True, exist_ok=True)
    scores.to_csv(local / "holdout_accounts.csv", index=False)
    metadata = {
        "train_accounts": len(train),
        "holdout_accounts": len(scores),
        "holdout_defaults": int(y.sum()),
        "holdout_default_rate": base_rate,
        "roc_auc": roc_auc_score(y, probabilities),
        "average_precision": average_precision_score(y, probabilities),
        "brier_score": brier_score_loss(y, probabilities),
        "baseline_brier_score": brier_score_loss(y, np.repeat(train["default_next_month"].mean(), len(y))),
        "mean_predicted_probability": probabilities.mean(),
        "split_seed": SEED,
        "features": FEATURES,
        "standardized_coefficients": dict(zip(
            FEATURES, model.named_steps["logisticregression"].coef_[0].tolist(), strict=True
        )),
    }
    (output / "model.json").write_text(json.dumps(metadata, indent=2) + "\n")
    print(f"Holdout ROC AUC {metadata['roc_auc']:.4f} on {len(scores):,} accounts")


def build(database, output, local):
    output.mkdir(parents=True, exist_ok=True)
    with duckdb.connect(str(database), read_only=True) as conn:
        portfolio_outputs(conn, output)
        model_outputs(conn, output, local)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", type=Path, default=DATABASE)
    parser.add_argument("--out", type=Path, default=REPORTS / "data")
    parser.add_argument("--local-out", type=Path, default=DATA)
    args = parser.parse_args()
    build(args.db, args.out, args.local_out)
