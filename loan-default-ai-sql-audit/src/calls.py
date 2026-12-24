"""Compare ways to order a collections call list on the held-out accounts.

The risk model is the one in src/risk.py: same features, same split. This script asks
which accounts to call first when a team can only make a limited number of calls.
"""

import json

import numpy as np
import pandas as pd
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import roc_auc_score
from sklearn.model_selection import train_test_split
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

from .explorer import CALL_ORDERS as ORDERS
from .settings import REPORTS, ROOT

SEED = 42
STEP = 25
HEADLINE_CALLS = 750
WORKBOOK = ROOT / "default of credit card clients.xls"
STATUS = ["PAY_0", "PAY_2", "PAY_3", "PAY_4", "PAY_5", "PAY_6"]


def load_accounts(path=WORKBOOK):
    source = pd.read_excel(path, header=1).sort_values("ID", ignore_index=True)
    delays = source[STATUS].clip(lower=0)
    limit = source["LIMIT_BAL"]
    return pd.DataFrame({
        "log_credit_limit": np.log(limit),
        "september_bill_to_limit": source["BILL_AMT1"] / limit,
        "september_payment_to_limit": source["PAY_AMT1"] / limit,
        "six_month_paid_to_limit": source[[f"PAY_AMT{i}" for i in range(1, 7)]].sum(axis=1) / limit,
        "delayed_months": (delays > 0).sum(axis=1),
        "max_delay_code": delays.max(axis=1),
        "september_delayed": (delays["PAY_0"] > 0).astype(int),
        "balance": source["BILL_AMT1"].clip(lower=0).astype(float),
        "defaulted": source["default payment next month"].astype(int),
        "Sex": source["SEX"].map({1: "Men", 2: "Women"}),
        "Age": pd.cut(source["AGE"], [0, 29, 39, 49, 200],
                      labels=["Under 30", "30 to 39", "40 to 49", "50 and over"]).astype(str),
    })


FEATURES = ["log_credit_limit", "september_bill_to_limit", "september_payment_to_limit",
            "six_month_paid_to_limit", "delayed_months", "max_delay_code", "september_delayed"]


def score_holdout(accounts, seed=SEED):
    train, holdout = train_test_split(
        accounts, test_size=0.25, stratify=accounts["defaulted"], random_state=seed
    )
    model = make_pipeline(StandardScaler(), LogisticRegression(max_iter=1000, random_state=SEED))
    model.fit(train[FEATURES], train["defaulted"])
    return holdout.assign(risk=model.predict_proba(holdout[FEATURES])[:, 1])


def priorities(scored):
    """Every order uses only what was known in September, never the outcome."""
    return {
        "risk_x_balance": scored["risk"] * scored["balance"],
        "late_then_balance": (scored["delayed_months"] > 0) * 1e9 + scored["balance"],
        "balance": scored["balance"],
        "risk": scored["risk"],
    }


def cumulative(scored, priority):
    ranked = scored.assign(priority=priority).sort_values("priority", ascending=False, kind="stable")
    ranked["unpaid"] = ranked["balance"] * ranked["defaulted"]
    return ranked


def balance_reached(scored, priority, calls):
    ranked = cumulative(scored, priority)
    return ranked["unpaid"].head(calls).sum() / ranked["unpaid"].sum()


def call_curves(scored):
    rows = []
    for name, priority in priorities(scored).items():
        ranked = cumulative(scored, priority)
        unpaid, defaults = ranked["unpaid"].cumsum(), ranked["defaulted"].cumsum()
        expected = ranked["risk"] * ranked["balance"]
        rows.append(dict(order=name, calls=0, unpaid_reached=0.0, defaults_reached=0,
                         share_unpaid=0.0, share_defaults=0.0, next_expected=float(expected.iloc[0])))
        for calls in range(STEP, len(ranked) + 1, STEP):
            rows.append(dict(
                order=name, calls=calls,
                unpaid_reached=float(unpaid.iloc[calls - 1]), defaults_reached=int(defaults.iloc[calls - 1]),
                share_unpaid=unpaid.iloc[calls - 1] / unpaid.iloc[-1],
                share_defaults=defaults.iloc[calls - 1] / defaults.iloc[-1],
                next_expected=float(expected.iloc[calls]) if calls < len(ranked) else 0.0,
            ))
    return pd.DataFrame(rows)


def bootstrap_gap(scored, base, draws=1000):
    """95% range for the extra share of unpaid balance reached at the headline number of calls."""
    generator = np.random.default_rng(SEED)
    chance, balance = scored["risk"].to_numpy(), scored["balance"].to_numpy()
    unpaid = balance * scored["defaulted"].to_numpy()
    scores = {name: values.to_numpy() for name, values in priorities(scored).items()}
    calls = HEADLINE_CALLS
    gaps = []
    for _ in range(draws):
        pick = generator.integers(0, len(chance), len(chance))
        total = unpaid[pick].sum()
        share = {
            name: unpaid[pick][np.argsort(-scores[name][pick], kind="stable")[:calls]].sum() / total
            for name in ("risk_x_balance", base)
        }
        gaps.append(share["risk_x_balance"] - share[base])
    return [float(value) for value in np.percentile(gaps, [2.5, 97.5])]


def group_check(scored):
    ranked = cumulative(scored, priorities(scored)["risk_x_balance"])
    ranked["called"] = np.arange(len(ranked)) < HEADLINE_CALLS
    rows = []
    for field in ("Sex", "Age"):
        for group, part in ranked.groupby(field):
            rows.append({
                "field": field, "group": group, "accounts": len(part),
                "default_rate": part["defaulted"].mean(), "average_risk": part["risk"].mean(),
                "share_called": part["called"].mean(),
                "unpaid_reached": part.loc[part["called"], "unpaid"].sum() / part["unpaid"].sum(),
            })
    order = {"Men": 0, "Women": 1, "Under 30": 2, "30 to 39": 3, "40 to 49": 4, "50 and over": 5}
    return pd.DataFrame(rows).sort_values("group", key=lambda column: column.map(order), ignore_index=True)


def build(output=REPORTS / "data"):
    accounts = load_accounts()
    scored = score_holdout(accounts)
    call_curves(scored).to_csv(output / "call_curves.csv", index=False, float_format="%.6g")
    group_check(scored).to_csv(output / "call_groups.csv", index=False, float_format="%.6g")
    repeats = []
    for seed in range(10):
        repeat = score_holdout(accounts, seed)
        repeats.append({name: balance_reached(repeat, values, HEADLINE_CALLS)
                        for name, values in priorities(repeat).items()})
    summary = {
        "holdout_accounts": len(scored),
        "holdout_defaults": int(scored["defaulted"].sum()),
        "holdout_balance_ntd": float(scored["balance"].sum()),
        "unpaid_balance_ntd": float((scored["balance"] * scored["defaulted"]).sum()),
        "roc_auc": roc_auc_score(scored["defaulted"], scored["risk"]),
        "headline_calls": HEADLINE_CALLS,
        "share_unpaid": {name: balance_reached(scored, values, HEADLINE_CALLS)
                         for name, values in priorities(scored).items()},
        "gap_95": {name: bootstrap_gap(scored, name) for name in ORDERS if name != "risk_x_balance"},
        "ten_other_splits": {name: [min(r[name] for r in repeats), max(r[name] for r in repeats)] for name in ORDERS},
        "split_wins": int(sum(r["risk_x_balance"] > max(r[n] for n in ORDERS if n != "risk_x_balance") for r in repeats)),
    }
    (output / "calls.json").write_text(json.dumps(summary, indent=2) + "\n", newline="\n")
    return summary


if __name__ == "__main__":
    print(json.dumps(build(), indent=2))
