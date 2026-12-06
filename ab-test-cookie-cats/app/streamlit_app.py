"""A/B test calculator: plan a test, see what it can detect, and check a result.

Run locally:  streamlit run app/streamlit_app.py
"""
import sys
from math import ceil
from pathlib import Path

import altair as alt
import numpy as np
import pandas as pd
import streamlit as st

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
import abtest as ab  # noqa: E402

st.set_page_config(page_title="A/B test calculator", page_icon="🧪", layout="centered")

BLUE, ORANGE, GREY = "#257de0", "#f47230", "#666666"


def pct(x: float, d: int = 2) -> str:
    return f"{x * 100:.{d}f}%"


def pp(x: float, d: int = 2) -> str:
    return f"{x * 100:+.{d}f} pp"


st.title("A/B test calculator")
st.caption(
    "Plan how many users a test needs, see what a test of a given size can detect, and check whether "
    "a result is real or noise. Every number comes with a plain-language explanation."
)

with st.sidebar:
    st.header("Test settings")
    alpha = st.select_slider(
        "Significance level (α)", options=[0.01, 0.05, 0.10], value=0.05,
        help="How often you accept a false alarm: calling a winner when there is no real difference. "
             "0.05 means 1 in 20.",
    )
    power = st.select_slider(
        "Power", options=[0.70, 0.80, 0.90, 0.95], value=0.80,
        help="How often the test catches a real effect of the size you care about. 80% is the usual "
             "choice; it still misses 1 real effect in 5.",
    )
    two_sided = st.radio(
        "Direction", ["Two-sided (either direction)", "One-sided (only an increase)"], index=0,
        help="Two-sided is the safe default. Use one-sided only if a drop would lead to exactly the same "
             "decision as no change.",
    ).startswith("Two")
    st.divider()
    st.caption("Built as part of an A/B testing case study on the Cookie Cats dataset. "
               "Formulas are in `src/abtest.py` and tested against statsmodels.")

tab_plan, tab_mde, tab_check, tab_learn = st.tabs(
    ["1 · Plan a test", "2 · What can I detect?", "3 · Check a result", "4 · How it works"]
)

# ---------------------------------------------------------------------------
with tab_plan:
    st.subheader("How many users do I need?")
    c1, c2 = st.columns(2)
    baseline = c1.number_input(
        "Current conversion rate (%)", 0.1, 99.0, 19.0, 0.5,
        help="What the metric is today, for example 7-day retention or click-through rate.",
    ) / 100
    mde_mode = c2.radio("Smallest change worth detecting, as", ["Percentage points", "Relative %"],
                        horizontal=True)
    if mde_mode == "Percentage points":
        mde = c2.number_input("Change (percentage points)", 0.05, 50.0, 1.0, 0.1) / 100
    else:
        rel = c2.number_input("Change (relative %)", 0.5, 500.0, 5.0, 0.5) / 100
        mde = baseline * rel
    c3, c4 = st.columns(2)
    split = c3.slider("Share of users in the new version (%)", 10, 90, 50, 5,
                      help="50/50 needs the fewest users in total.") / 100
    daily = c4.number_input("Users entering the test per day", 1, 10_000_000, 2_000, 100)

    target = baseline + mde
    if not 0 < target < 1:
        st.error("Baseline plus the change must stay between 0% and 100%.")
    else:
        ratio = split / (1 - split)
        n_c, n_t = ab.sample_size_per_group(baseline, mde, alpha, power, two_sided, ratio)
        total = n_c + n_t
        days = ceil(total / daily)

        m1, m2, m3 = st.columns(3)
        m1.metric("Control users", f"{n_c:,}")
        m2.metric("New-version users", f"{n_t:,}")
        m3.metric("Days to run", f"{days:,}", help="Round this up to whole weeks so every weekday is "
                                                   "covered equally.")
        weeks = ceil(days / 7)
        st.success(
            f"To have a **{power:.0%} chance** of detecting a move from **{pct(baseline)}** to "
            f"**{pct(target)}** ({pp(mde)}, {mde / baseline:+.1%} relative), you need **{total:,} users** "
            f"in total. At {daily:,} users a day that is **{days} days**. Plan for **{weeks} full "
            f"week{'s' if weeks > 1 else ''}** so weekday and weekend behaviour are both included."
        )
        if days < 7:
            st.info("Even if you reach the sample size sooner, run for at least one full week. "
                    "Monday users behave differently from Saturday users.")

        st.markdown("**How the required sample changes with the effect size**")
        grid = np.linspace(max(mde * 0.4, 0.0005), mde * 2.5, 40)
        rows = []
        for g in grid:
            if 0 < baseline + g < 1:
                rows.append({"Change (pp)": g * 100,
                             "Total users needed": sum(ab.sample_size_per_group(baseline, g, alpha, power,
                                                                                 two_sided, ratio))})
        curve = pd.DataFrame(rows)
        chart = alt.Chart(curve).mark_line(color=BLUE, strokeWidth=2).encode(
            x=alt.X("Change (pp):Q", title="Smallest change to detect (percentage points)"),
            y=alt.Y("Total users needed:Q", title="Total users needed", axis=alt.Axis(format="~s")),
            tooltip=[alt.Tooltip("Change (pp):Q", format=".2f"), alt.Tooltip("Total users needed:Q", format=",")],
        )
        point = alt.Chart(pd.DataFrame({"Change (pp)": [mde * 100], "Total users needed": [total]})).mark_point(
            color=BLUE, filled=True, size=90).encode(x="Change (pp):Q", y="Total users needed:Q")
        st.altair_chart((chart + point).properties(height=260), use_container_width=True)
        st.caption("Halving the change you want to detect roughly **quadruples** the users you need. "
                   "That is why tiny effects are so expensive to prove.")

# ---------------------------------------------------------------------------
with tab_mde:
    st.subheader("I only have so many users. What can I detect?")
    c1, c2 = st.columns(2)
    base2 = c1.number_input("Current conversion rate (%)", 0.1, 99.0, 10.0, 0.5, key="b2") / 100
    n_each = c2.number_input("Users per group", 10, 100_000_000, 300, 50)
    mde2 = ab.minimum_detectable_effect(base2, n_each, n_each, alpha, power, two_sided)
    st.metric("Smallest change you can reliably detect", f"{mde2 * 100:.2f} pp",
              f"{mde2 / base2:.0%} relative", delta_color="off")
    st.write(
        f"With **{n_each:,} users per group** and a baseline of **{pct(base2)}**, the test has a "
        f"{power:.0%} chance of catching a change only if it is at least **{pp(mde2)}** "
        f"(from {pct(base2)} to {pct(min(base2 + mde2, 1))}). Smaller real changes will usually come out "
        "as \"not significant\", which does **not** mean there is no effect."
    )
    if mde2 / base2 > 0.3:
        st.warning("This test can only catch very large changes (over 30% relative). Most product changes "
                   "move metrics by a few percent. Consider a bigger audience, a longer run, or a metric "
                   "with a higher baseline rate.")

    st.markdown("**Power for different true effects at this size**")
    effects = np.linspace(mde2 * 0.1, mde2 * 2, 40)
    pw = pd.DataFrame({
        "True change (pp)": effects * 100,
        "Power (%)": [ab.power_two_proportions(base2, e, n_each, n_each, alpha, two_sided) * 100
                      if base2 + e < 1 else np.nan for e in effects],
    })
    line = alt.Chart(pw).mark_line(color=ORANGE, strokeWidth=2).encode(
        x=alt.X("True change (pp):Q"), y=alt.Y("Power (%):Q", scale=alt.Scale(domain=[0, 100])),
        tooltip=[alt.Tooltip("True change (pp):Q", format=".2f"), alt.Tooltip("Power (%):Q", format=".0f")],
    )
    rule = alt.Chart(pd.DataFrame({"y": [power * 100]})).mark_rule(color=GREY, strokeDash=[4, 4]).encode(y="y:Q")
    st.altair_chart((line + rule).properties(height=240), use_container_width=True)

# ---------------------------------------------------------------------------
with tab_check:
    st.subheader("Is my result real or noise?")
    st.caption("Enter the final numbers once the planned sample size is reached. Checking every day and "
               "stopping at the first good-looking result inflates false wins (see tab 4).")
    c1, c2 = st.columns(2)
    c1.markdown("**Control (A)**")
    n_a = c1.number_input("Users", 1, 10**9, 44_700, key="na")
    x_a = c1.number_input("Conversions", 0, 10**9, 8_502, key="xa")
    c2.markdown("**New version (B)**")
    n_b = c2.number_input("Users", 1, 10**9, 45_489, key="nb")
    x_b = c2.number_input("Conversions", 0, 10**9, 8_279, key="xb")
    planned_split = st.slider("Planned share in B (%)", 10, 90, 50, 5, key="ps") / 100

    if x_a > n_a or x_b > n_b:
        st.error("Conversions cannot be more than users.")
    elif x_a == 0 and x_b == 0:
        st.error("Both groups have zero conversions; there is nothing to compare.")
    else:
        # 1. SRM
        _, p_srm = ab.srm_test([n_a, n_b], [1 - planned_split, planned_split])
        if p_srm < 0.01:
            st.error(
                f"**Sample ratio mismatch (p = {p_srm:.4f}).** You planned {planned_split:.0%} in B but got "
                f"{n_b / (n_a + n_b):.2%}. A gap this big is very unlikely by chance, so something in the "
                "assignment or logging is broken. Treat the result below with caution until you find out why."
            )
        else:
            st.success(f"Split check passed (sample ratio p = {p_srm:.2f}). The groups look as planned.")

        r = ab.two_proportion_test(x_a, n_a, x_b, n_b, alpha, two_sided)
        lo, hi = r.ci_low, r.ci_high
        if min(x_a, x_b, n_a - x_a, n_b - x_b) < 10:
            lo, hi = ab.newcombe_ci(x_a, n_a, x_b, n_b, alpha)
        m1, m2, m3 = st.columns(3)
        m1.metric("A rate", pct(r.p_c))
        m2.metric("B rate", pct(r.p_t), pp(r.diff))
        m3.metric("p-value", f"{r.p_value:.4f}")
        conf = 1 - alpha
        st.write(f"**Difference:** {pp(r.diff)} ({r.rel_lift:+.1%} relative). "
                 f"**{conf:.0%} confidence interval:** {pp(lo)} to {pp(hi)}.")

        sig = r.p_value < alpha
        if sig and r.diff > 0:
            verdict = (f"**B is better, and it is unlikely to be luck.** If there were truly no difference, a gap "
                       f"this big would show up only {r.p_value:.2%} of the time. The true improvement is "
                       f"probably between {pp(lo)} and {pp(hi)}.")
            st.success(verdict)
        elif sig:
            verdict = (f"**B is worse, and it is unlikely to be luck.** The true drop is probably between "
                       f"{pp(lo)} and {pp(hi)}. Don't ship B.")
            st.error(verdict)
        else:
            mde_here = ab.minimum_detectable_effect(r.p_c, n_a, n_b, alpha, power, two_sided)
            st.warning(
                f"**No clear winner.** A gap like this would show up {r.p_value:.0%} of the time even with no real "
                f"difference. The true effect could be anywhere from {pp(lo)} to {pp(hi)}. "
                f"This test could reliably detect changes of about {pp(mde_here)} or more, so a smaller real "
                "effect may still exist. \"Not significant\" is not the same as \"no effect\"."
            )

        b = ab.bayes_beta_binomial(x_a, n_a, x_b, n_b, draws=100_000)
        st.caption(f"Bayesian view (flat prior): {b['p_treatment_better']:.1%} chance that B is better than A.")

# ---------------------------------------------------------------------------
with tab_learn:
    st.subheader("The ideas behind the numbers")
    st.markdown(
        """
**Significance level (α).** The false-alarm rate you accept. At 0.05, if B is truly no different from A,
you will still call a winner 1 time in 20.

**Power.** The chance of catching a real effect of the size you chose. At 80%, you miss 1 real effect in 5.

**Minimum detectable effect (MDE).** The smallest change you care about. Choose it from the business case
("below 1 point, it's not worth the engineering time"), not from what looks achievable.

**Why sample size grows so fast.** Noise shrinks with the square root of the sample. To halve the noise you
need four times the users, so halving the MDE quadruples the sample.

**p-value.** If there were no real difference, how often would a gap at least this big appear by chance?
It is **not** the probability that B is better.

**Confidence interval.** The range of true effects consistent with the data. If it includes zero, you
cannot rule out "no effect". If it is wide, you have not learnt much either way.

**Sample ratio mismatch (SRM).** If you planned 50/50 and got 50.4/49.6 on 90,000 users, something is
broken: a bug, a redirect, a bot filter. A chi-square test flags it. Fix it before trusting the result.

**Peeking.** Checking the p-value every day and stopping as soon as it dips below 0.05 raises the real
false-alarm rate from 5% to 20% or more after 10 checks. Fix the sample size first and look once, or use
a sequential method designed for repeated looks.
        """
    )
    looks = st.slider("Simulate: how many times do you check before the test ends?", 1, 30, 10)
    sim = ab.simulate_peeking(0.10, 5_000, looks, n_sims=600, alpha=0.05, seed=looks)
    st.metric("False wins in A/A tests where nothing changed", f"{sim['fpr_peeking']:.0%}",
              f"{sim['fpr_peeking'] - 0.05:+.0%} vs the promised 5%", delta_color="inverse")
    st.caption("Based on 600 simulated A/A tests, 5,000 users per group, 10% baseline.")
