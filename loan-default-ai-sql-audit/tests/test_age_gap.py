import json

import pytest

from src import age_gap, calls
from src.settings import REPORTS


@pytest.fixture(scope="module")
def result():
    return age_gap.measure(calls.score_holdout(calls.load_accounts()))


def test_matches_the_published_file(result):
    published = json.loads((REPORTS / "data/age_gap.json").read_text())["main_split"]
    assert result == pytest.approx(published, abs=1e-3)


def test_matches_the_group_check_in_the_app(result):
    groups = calls.pd.read_csv(REPORTS / "data/call_groups.csv").set_index("group")["unpaid_reached"]
    assert result["reached_under_30"] == pytest.approx(groups["Under 30"], abs=1e-5)
    assert result["reached_30_to_39"] == pytest.approx(groups["30 to 39"], abs=1e-5)


def test_the_two_parts_add_up_to_the_gap(result):
    assert result["gap_from_balance_size"] + result["gap_at_similar_balance"] == pytest.approx(result["gap"])
