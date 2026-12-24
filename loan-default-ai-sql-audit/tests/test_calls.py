import json

import numpy as np
import pandas as pd
import pytest

from src import calls
from src.explorer import calls_worth_making
from src.settings import REPORTS


@pytest.fixture(scope="module")
def scored():
    return calls.score_holdout(calls.load_accounts())


def test_same_model_as_the_published_one(scored):
    published = json.loads((REPORTS / "data/model.json").read_text())
    assert calls.roc_auc_score(scored["defaulted"], scored["risk"]) == pytest.approx(published["roc_auc"], abs=1e-6)
    assert scored["defaulted"].sum() == published["holdout_defaults"]


def test_orders_do_not_use_the_outcome(scored):
    flipped = scored.assign(defaulted=1 - scored["defaulted"])
    for before, after in zip(calls.priorities(scored).values(), calls.priorities(flipped).values(), strict=True):
        assert before.equals(after)


def test_model_does_not_use_sex_or_age():
    assert not {"Sex", "Age"} & set(calls.FEATURES)


def test_curve_on_a_small_example():
    small = pd.DataFrame({"risk": [0.9, 0.4, 0.1], "balance": [10.0, 100.0, 50.0], "defaulted": [1, 1, 0],
                          "delayed_months": [3, 1, 0]})
    ways = calls.priorities(small)
    assert calls.balance_reached(small, ways["risk"], 1) == pytest.approx(10 / 110)
    assert calls.balance_reached(small, ways["risk_x_balance"], 1) == pytest.approx(100 / 110)


def test_published_files_match_a_fresh_run(scored):
    saved = pd.read_csv(REPORTS / "data/call_curves.csv")
    fresh = calls.call_curves(scored)
    assert saved["order"].tolist() == fresh["order"].tolist()
    assert np.allclose(saved["share_unpaid"], fresh["share_unpaid"], atol=1e-5)
    assert (saved.groupby("order")["share_unpaid"].diff().dropna() >= 0).all()


def test_stopping_rule():
    curves = pd.read_csv(REPORTS / "data/call_curves.csv")
    normal = calls_worth_making(curves, cost=300, saved=0.05)
    assert calls_worth_making(curves, cost=1000, saved=0.05)["calls"] < normal["calls"]
    assert calls_worth_making(curves, cost=10, saved=0.30)["calls"] > normal["calls"]
    assert normal["net"] > normal["net_risk_order"]
