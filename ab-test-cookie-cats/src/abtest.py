"""Small, dependency-light statistics toolkit for A/B tests on conversion-style metrics.

Everything here is written out from the formulas (numpy + scipy only) so the maths is
visible. The test suite checks each function against statsmodels.

Used by the analysis notebook, the Streamlit calculator and the Telegram experiment.
"""
from __future__ import annotations

from dataclasses import dataclass
from math import ceil, sqrt

import numpy as np
from scipy import stats


# ---------------------------------------------------------------------------
# Sample size and power
# ---------------------------------------------------------------------------

def _z(alpha: float, two_sided: bool) -> float:
    return stats.norm.ppf(1 - alpha / 2) if two_sided else stats.norm.ppf(1 - alpha)


def sample_size_per_group(
    p_control: float,
    mde_abs: float,
    alpha: float = 0.05,
    power: float = 0.80,
    two_sided: bool = True,
    ratio: float = 1.0,
) -> tuple[int, int]:
    """Users needed in (control, treatment) to detect an absolute lift of `mde_abs`.

    Classic two-proportion formula with unpooled variance under the alternative and
    pooled variance under the null (Fleiss). `ratio` = n_treatment / n_control.
    """
    if not 0 < p_control < 1:
        raise ValueError("p_control must be between 0 and 1")
    p_t = p_control + mde_abs
    if not 0 < p_t < 1:
        raise ValueError("p_control + mde_abs must be between 0 and 1")
    if mde_abs == 0:
        raise ValueError("mde_abs cannot be 0")

    z_a = _z(alpha, two_sided)
    z_b = stats.norm.ppf(power)
    p_bar = (p_control + ratio * p_t) / (1 + ratio)
    num = (
        z_a * sqrt(p_bar * (1 - p_bar) * (1 + 1 / ratio))
        + z_b * sqrt(p_control * (1 - p_control) + p_t * (1 - p_t) / ratio)
    ) ** 2
    n_c = num / mde_abs**2
    return ceil(n_c), ceil(n_c * ratio)


def power_two_proportions(
    p_control: float,
    mde_abs: float,
    n_control: int,
    n_treatment: int,
    alpha: float = 0.05,
    two_sided: bool = True,
) -> float:
    """Probability the z-test rejects H0 when the true absolute lift is `mde_abs`."""
    p_t = p_control + mde_abs
    p_bar = (n_control * p_control + n_treatment * p_t) / (n_control + n_treatment)
    se0 = sqrt(p_bar * (1 - p_bar) * (1 / n_control + 1 / n_treatment))
    se1 = sqrt(p_control * (1 - p_control) / n_control + p_t * (1 - p_t) / n_treatment)
    z_a = _z(alpha, two_sided)
    d = abs(mde_abs)
    pw = stats.norm.cdf((d - z_a * se0) / se1)
    if two_sided:
        pw += stats.norm.cdf((-d - z_a * se0) / se1)
    return float(pw)


def minimum_detectable_effect(
    p_control: float,
    n_control: int,
    n_treatment: int,
    alpha: float = 0.05,
    power: float = 0.80,
    two_sided: bool = True,
) -> float:
    """Smallest absolute lift detectable with the given sizes (solved numerically)."""
    lo, hi = 1e-6, min(1 - p_control, 0.999) - 1e-6
    for _ in range(100):
        mid = (lo + hi) / 2
        if power_two_proportions(p_control, mid, n_control, n_treatment, alpha, two_sided) < power:
            lo = mid
        else:
            hi = mid
    return hi


# ---------------------------------------------------------------------------
# Sanity checks
# ---------------------------------------------------------------------------

def srm_test(observed: list[int], expected_share: list[float] | None = None) -> tuple[float, float]:
    """Sample ratio mismatch: chi-square goodness of fit. Returns (chi2, p_value)."""
    observed = np.asarray(observed, dtype=float)
    if expected_share is None:
        expected_share = [1 / len(observed)] * len(observed)
    expected = observed.sum() * np.asarray(expected_share, dtype=float)
    chi2, p = stats.chisquare(observed, expected)
    return float(chi2), float(p)


# ---------------------------------------------------------------------------
# Inference on the difference
# ---------------------------------------------------------------------------

@dataclass
class TwoPropResult:
    x_c: int
    n_c: int
    x_t: int
    n_t: int
    p_c: float
    p_t: float
    diff: float           # p_t - p_c (absolute, in proportion units)
    rel_lift: float       # diff / p_c
    ci_low: float         # Wald CI on diff (unpooled SE)
    ci_high: float
    rel_ci_low: float     # CI on relative lift (delta method on log ratio)
    rel_ci_high: float
    z: float              # pooled z statistic
    p_value: float

    def as_dict(self) -> dict:
        return self.__dict__.copy()


def two_proportion_test(
    x_c: int, n_c: int, x_t: int, n_t: int, alpha: float = 0.05, two_sided: bool = True
) -> TwoPropResult:
    """Two-proportion z-test (pooled SE) with a Wald CI on the difference (unpooled SE)."""
    p_c, p_t = x_c / n_c, x_t / n_t
    diff = p_t - p_c
    p_pool = (x_c + x_t) / (n_c + n_t)
    se_pool = sqrt(p_pool * (1 - p_pool) * (1 / n_c + 1 / n_t))
    z = diff / se_pool
    p_value = 2 * stats.norm.sf(abs(z)) if two_sided else stats.norm.sf(z)

    se = sqrt(p_c * (1 - p_c) / n_c + p_t * (1 - p_t) / n_t)
    zc = stats.norm.ppf(1 - alpha / 2)
    # relative lift CI via log(risk ratio)
    se_log_rr = sqrt((1 - p_t) / x_t + (1 - p_c) / x_c) if x_t and x_c else float("nan")
    rr = p_t / p_c if p_c else float("nan")
    return TwoPropResult(
        x_c, n_c, x_t, n_t, p_c, p_t, diff, diff / p_c if p_c else float("nan"),
        diff - zc * se, diff + zc * se,
        rr * np.exp(-zc * se_log_rr) - 1, rr * np.exp(zc * se_log_rr) - 1,
        z, float(p_value),
    )


def newcombe_ci(x_c: int, n_c: int, x_t: int, n_t: int, alpha: float = 0.05) -> tuple[float, float]:
    """Newcombe hybrid score CI for p_t - p_c (better than Wald for small n / extreme p)."""
    z = stats.norm.ppf(1 - alpha / 2)

    def wilson(x, n):
        p = x / n
        centre = (p + z**2 / (2 * n)) / (1 + z**2 / n)
        half = z * sqrt(p * (1 - p) / n + z**2 / (4 * n**2)) / (1 + z**2 / n)
        return centre - half, centre + half

    p_c, p_t = x_c / n_c, x_t / n_t
    l_c, u_c = wilson(x_c, n_c)
    l_t, u_t = wilson(x_t, n_t)
    d = p_t - p_c
    lo = d - sqrt((p_t - l_t) ** 2 + (u_c - p_c) ** 2)
    hi = d + sqrt((u_t - p_t) ** 2 + (p_c - l_c) ** 2)
    return lo, hi


def bootstrap_diff(
    y_c: np.ndarray, y_t: np.ndarray, n_boot: int = 10_000, seed: int = 42, stat=np.mean
) -> np.ndarray:
    """Bootstrap distribution of stat(y_t) - stat(y_c), resampling each arm independently."""
    rng = np.random.default_rng(seed)
    y_c, y_t = np.asarray(y_c), np.asarray(y_t)
    if stat is np.mean and set(np.unique(np.concatenate([y_c, y_t]))) <= {0, 1}:
        # binary metric: resampling n Bernoulli draws == a binomial draw. Exact and fast.
        bc = rng.binomial(len(y_c), y_c.mean(), n_boot) / len(y_c)
        bt = rng.binomial(len(y_t), y_t.mean(), n_boot) / len(y_t)
        return bt - bc
    out = np.empty(n_boot)
    for i in range(n_boot):
        out[i] = stat(rng.choice(y_t, len(y_t))) - stat(rng.choice(y_c, len(y_c)))
    return out


def permutation_pvalue(y_c, y_t, n_perm: int = 10_000, seed: int = 7) -> float:
    """Two-sided permutation test on the difference in means (assumption-free p-value)."""
    rng = np.random.default_rng(seed)
    y = np.concatenate([y_c, y_t]).astype(float)
    n_c = len(y_c)
    obs = abs(np.mean(y_t) - np.mean(y_c))
    total = y.sum()
    hits = 0
    for _ in range(n_perm):
        idx = rng.permutation(len(y))[:n_c]
        s_c = y[idx].sum()
        d = abs((total - s_c) / (len(y) - n_c) - s_c / n_c)
        hits += d >= obs - 1e-12
    return (hits + 1) / (n_perm + 1)


def non_inferiority_test(
    x_c: int, n_c: int, x_t: int, n_t: int, margin: float, alpha: float = 0.05
) -> tuple[float, float]:
    """One-sided test of H0: p_t - p_c <= -margin  vs  H1: p_t - p_c > -margin.

    Returns (z, p_value). A small p-value means the treatment is NOT worse by more than
    `margin` (used for guardrail metrics).
    """
    p_c, p_t = x_c / n_c, x_t / n_t
    se = sqrt(p_c * (1 - p_c) / n_c + p_t * (1 - p_t) / n_t)
    z = (p_t - p_c + margin) / se
    return float(z), float(stats.norm.sf(z))


def bayes_beta_binomial(
    x_c: int, n_c: int, x_t: int, n_t: int, draws: int = 200_000, seed: int = 1
) -> dict:
    """Beta(1,1) priors. Returns P(treatment > control) and expected loss of each choice."""
    rng = np.random.default_rng(seed)
    pc = rng.beta(1 + x_c, 1 + n_c - x_c, draws)
    pt = rng.beta(1 + x_t, 1 + n_t - x_t, draws)
    return {
        "p_treatment_better": float((pt > pc).mean()),
        "expected_loss_ship_treatment": float(np.maximum(pc - pt, 0).mean()),
        "expected_loss_keep_control": float(np.maximum(pt - pc, 0).mean()),
        "diff_ci95": tuple(np.percentile(pt - pc, [2.5, 97.5]).tolist()),
    }


def holm_adjust(pvals: list[float]) -> list[float]:
    """Holm-Bonferroni adjusted p-values (controls family-wise error across metrics)."""
    m = len(pvals)
    order = np.argsort(pvals)
    adj = np.empty(m)
    running = 0.0
    for rank, i in enumerate(order):
        running = max(running, (m - rank) * pvals[i])
        adj[i] = min(running, 1.0)
    return adj.tolist()


# ---------------------------------------------------------------------------
# Peeking simulation
# ---------------------------------------------------------------------------

def simulate_peeking(
    p: float, n_per_group: int, n_looks: int, n_sims: int = 2000, alpha: float = 0.05, seed: int = 0
) -> dict:
    """A/A simulation: how often do we 'find' an effect if we check after every look
    and stop at the first p < alpha? Returns the false positive rate with and without peeking.
    """
    rng = np.random.default_rng(seed)
    looks = np.linspace(n_per_group / n_looks, n_per_group, n_looks).astype(int)
    z_crit = stats.norm.ppf(1 - alpha / 2)
    peek_hits = final_hits = 0
    for _ in range(n_sims):
        a = rng.random(n_per_group) < p
        b = rng.random(n_per_group) < p
        ca, cb = np.cumsum(a)[looks - 1], np.cumsum(b)[looks - 1]
        pa, pb = ca / looks, cb / looks
        pp = (ca + cb) / (2 * looks)
        se = np.sqrt(pp * (1 - pp) * 2 / looks)
        z = np.abs(pb - pa) / np.where(se == 0, np.inf, se)
        peek_hits += bool((z > z_crit).any())
        final_hits += bool(z[-1] > z_crit)
    return {"fpr_peeking": peek_hits / n_sims, "fpr_fixed_horizon": final_hits / n_sims, "looks": n_looks}
