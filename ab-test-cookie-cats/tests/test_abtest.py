"""Check the hand-written formulas against statsmodels / scipy reference implementations."""
import sys
from pathlib import Path

import numpy as np
import pytest
from statsmodels.stats.power import NormalIndPower
from statsmodels.stats.proportion import proportion_effectsize, proportions_ztest, confint_proportions_2indep

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
import abtest as ab  # noqa: E402


def test_ztest_matches_statsmodels():
    r = ab.two_proportion_test(8502, 44700, 8279, 45489)
    z, p = proportions_ztest([8279, 8502], [45489, 44700])
    assert r.z == pytest.approx(z, rel=1e-9)
    assert r.p_value == pytest.approx(p, rel=1e-9)


def test_wald_ci_matches_statsmodels():
    r = ab.two_proportion_test(8502, 44700, 8279, 45489)
    lo, hi = confint_proportions_2indep(8279, 45489, 8502, 44700, method="wald", compare="diff")
    assert (r.ci_low, r.ci_high) == pytest.approx((lo, hi), rel=1e-6)


def test_newcombe_matches_statsmodels():
    lo, hi = ab.newcombe_ci(30, 120, 45, 130)
    slo, shi = confint_proportions_2indep(45, 130, 30, 120, method="newcomb", compare="diff")
    assert (lo, hi) == pytest.approx((slo, shi), rel=1e-6)


def test_sample_size_close_to_cohen_h():
    # Fleiss formula and arcsine (Cohen's h) approximation agree within ~1%
    n, _ = ab.sample_size_per_group(0.19, 0.01)
    h = proportion_effectsize(0.20, 0.19)
    n_h = NormalIndPower().solve_power(effect_size=h, alpha=0.05, power=0.8)
    assert n == pytest.approx(n_h, rel=0.01)


def test_power_roundtrip():
    n_c, n_t = ab.sample_size_per_group(0.10, 0.02, power=0.8)
    assert ab.power_two_proportions(0.10, 0.02, n_c, n_t) == pytest.approx(0.80, abs=0.005)
    mde = ab.minimum_detectable_effect(0.10, n_c, n_t)
    assert mde == pytest.approx(0.02, rel=0.01)


def test_srm():
    chi2, p = ab.srm_test([44700, 45489])
    assert p < 0.01
    assert ab.srm_test([5000, 5000])[1] == pytest.approx(1.0)


def test_holm():
    assert ab.holm_adjust([0.01, 0.04, 0.03]) == pytest.approx([0.03, 0.06, 0.06])


def test_bootstrap_centered():
    rng = np.random.default_rng(0)
    a, b = (rng.random(5000) < 0.2).astype(int), (rng.random(5000) < 0.25).astype(int)
    d = ab.bootstrap_diff(a, b, 4000)
    assert d.mean() == pytest.approx(b.mean() - a.mean(), abs=0.002)


def test_peeking_inflates_false_positives():
    r = ab.simulate_peeking(0.2, 2000, 20, n_sims=500)
    assert r["fpr_peeking"] > r["fpr_fixed_horizon"]


def test_telegram_analysis_on_simulated_log():
    import pandas as pd
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "telegram_experiment"))
    import analyze
    root = Path(__file__).resolve().parents[1]
    out = analyze.analyse(pd.read_csv(root / "telegram_experiment" / "example_send_log_SIMULATED.csv"), n_boot=500)
    assert out["subscribers"]["A"] + out["subscribers"]["B"] == 300
    assert out["power"]["power_for_target"] < 0.8


def test_assignment_is_stable_and_balanced():
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "telegram_experiment"))
    import assign
    v = [assign.variant_for(i, "salt") for i in range(10_000)]
    assert v == [assign.variant_for(i, "salt") for i in range(10_000)]
    assert ab.srm_test([v.count("A"), v.count("B")])[1] > 0.001
