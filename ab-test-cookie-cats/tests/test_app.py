"""Smoke test: the Streamlit app renders every tab without exceptions."""
from pathlib import Path

from streamlit.testing.v1 import AppTest

APP = str(Path(__file__).resolve().parents[1] / "app" / "streamlit_app.py")


def test_app_runs_with_defaults():
    at = AppTest.from_file(APP, default_timeout=60).run()
    assert not at.exception
    labels = [m.label for m in at.metric]
    assert "Control users" in labels and "p-value" in labels
    # default inputs = Cookie Cats 7-day retention -> SRM error and "B is worse"
    assert any("Sample ratio mismatch" in e.value for e in at.error)
    assert any("B is worse" in e.value for e in at.error)


def test_app_small_sample_warns():
    at = AppTest.from_file(APP, default_timeout=60).run()
    at.number_input(key="na").set_value(200)
    at.number_input(key="xa").set_value(20)
    at.number_input(key="nb").set_value(200)
    at.number_input(key="xb").set_value(26)
    at.run()
    assert not at.exception
    assert any("No clear winner" in w.value for w in at.warning)
