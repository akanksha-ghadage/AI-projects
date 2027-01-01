"""Why does the call list reach less of the unpaid balance for customers under 30?

Splits the gap with ages 30 to 39 into two parts: younger customers owing different amounts,
and a different reach for customers who owe similar amounts. Repeats it on 30 random splits.
"""

import json

import pandas as pd

from .calls import HEADLINE_CALLS, SEED, load_accounts, priorities, roc_auc_score, score_holdout
from .settings import REPORTS

YOUNGER, OLDER = "Under 30", "30 to 39"
BALANCE_BANDS = [-1, 20_000, 50_000, 100_000, 200_000, float("inf")]
SPLITS = 30


def reached(part):
    return part.loc[part["called"], "unpaid"].sum() / part["unpaid"].sum()


def add_calls(scored):
    priority = priorities(scored)["risk_x_balance"]
    by_age = priority.groupby(scored["Age"])
    share = HEADLINE_CALLS / len(scored)
    return scored.assign(
        priority=priority,
        unpaid=scored["balance"] * scored["defaulted"],
        band=pd.cut(scored["balance"], BALANCE_BANDS),
        called=priority.rank(ascending=False, method="first") <= HEADLINE_CALLS,
        called_equal_share=by_age.rank(ascending=False, method="first") <= by_age.transform("size") * share,
    )


def split_gap(younger, older):
    """Kitagawa decomposition of the gap by balance band. The two parts add up to the gap."""
    def by_band(part):
        unpaid = part.groupby("band", observed=False)["unpaid"].sum()
        found = part[part["called"]].groupby("band", observed=False)["unpaid"].sum()
        return unpaid / unpaid.sum(), (found / unpaid).fillna(0)

    (mix_y, reach_y), (mix_o, reach_o) = by_band(younger), by_band(older)
    balance = ((mix_o - mix_y) * (reach_o + reach_y) / 2).sum()
    similar = ((reach_o - reach_y) * (mix_o + mix_y) / 2).sum()
    return float(balance), float(similar)


def measure(scored):
    data = add_calls(scored)
    equal = data.assign(called=data["called_equal_share"])
    younger, older = (data[data["Age"] == age] for age in (YOUNGER, OLDER))
    balance, similar = split_gap(younger, older)
    return {
        "reached_all": reached(data),
        "reached_under_30": reached(younger),
        "reached_30_to_39": reached(older),
        "gap": reached(older) - reached(younger),
        "gap_from_balance_size": balance,
        "gap_at_similar_balance": similar,
        "called_under_30": younger["called"].mean(),
        "called_30_to_39": older["called"].mean(),
        "auc_under_30": roc_auc_score(younger["defaulted"], younger["risk"]),
        "auc_30_to_39": roc_auc_score(older["defaulted"], older["risk"]),
        "equal_share_all": reached(equal),
        "equal_share_under_30": reached(equal[equal["Age"] == YOUNGER]),
        "equal_share_30_to_39": reached(equal[equal["Age"] == OLDER]),
    }


def build(output=REPORTS / "data"):
    accounts = load_accounts()
    repeats = pd.DataFrame([measure(score_holdout(accounts, seed)) for seed in range(SPLITS)])
    summary = {
        "calls": HEADLINE_CALLS,
        "main_split": {name: round(float(value), 4) for name, value in measure(score_holdout(accounts, SEED)).items()},
        "random_splits": SPLITS,
        "splits_with_a_gap": int((repeats["gap"] > 0).sum()),
        "average": repeats.mean().round(4).to_dict(),
        "lowest": repeats.min().round(4).to_dict(),
        "highest": repeats.max().round(4).to_dict(),
    }
    (output / "age_gap.json").write_text(json.dumps(summary, indent=2) + "\n", newline="\n")
    return summary


if __name__ == "__main__":
    print(json.dumps(build(), indent=2))
