# A/B test case study: should Cookie Cats move its first gate from level 30 to 40?

**Question.** A mobile game tested moving its first "gate" (a forced wait-or-pay pause) from level 30 to level 40 on 90,189 new players. Should it ship?

**Answer.** No. Moving the gate lowered 7-day retention by **0.82 percentage points** (19.02% → 18.20%, 95% CI −1.33 to −0.31, p = 0.002), and the 1-day retention guardrail failed its non-inferiority test. But the test also **failed its sample ratio check** (p = 0.009). I traced the whole imbalance to players who quit before level 30 and never saw either gate, which means the headline overstates the harm. The corrected estimate is about **−0.3 to −0.5 pp**. Still negative, still don't ship, and fix the assignment bug before the next test.

→ [One-page decision memo](reports/02_decision_memo.md) · [Full analysis notebook](notebooks/cookie_cats_ab_test.ipynb) · [Pre-registered plan](reports/01_pre_registration.md) · **[Live calculator app](https://ab-test-sample-size-calculator.streamlit.app/)**

![Effect by population](reports/figures/03_forest_triggered.png)

## What makes this different from the usual Cookie Cats notebook

Most public analyses of this dataset run a bootstrap, find that gate_30 wins, and stop. This one treats it the way a product analytics team would:

1. **Plan before results.** Hypothesis, primary metric, guardrail, MDE (1 pp) and the decision rule are written down first ([plan](reports/01_pre_registration.md)).
2. **Power analysis.** The test needed 24,641 players per group and had about 45,000. It could detect changes down to 0.74 pp.
3. **Sanity checks first.** No duplicates and nobody in both groups, but a **sample ratio mismatch** (50.44% in treatment, χ² p = 0.009) that most analyses miss.
4. **Root cause of the SRM.** The game is identical in both arms before level 30, so "reached level 30" is a segment the treatment cannot affect. All 832 extra treatment players are early quitters (SRM p = 0.0005 there). Among players who reached the gate, the split is 16,656 vs 16,613 (p = 0.81).
5. **Triggered analysis.** Among players exposed to a gate the effect is −0.87 pp (p = 0.11). Diluted to the whole population that is about −0.3 pp, and a mix-adjusted estimate gives −0.5 pp, against the −0.8 pp headline.
6. **Five ways to the same answer.** z-test, Wald and Newcombe CIs, bootstrap (10,000 resamples), permutation test, and a Bayesian Beta-Binomial model (99.9% chance gate_40 is worse). Holm correction across metrics.
7. **Guardrail done right.** "1-day retention p = 0.07, so no harm" is the usual reading. A non-inferiority test shows we **cannot** rule out more than 1 pp of harm.
8. **Peeking simulation.** 1,000 A/A tests per setting show that checking 20 times and stopping at the first p < 0.05 raises the false positive rate from 5% to about 25%.
9. **Tested code.** The statistics are written from the formulas in [`src/abtest.py`](src/abtest.py) and checked against statsmodels by 13 tests.

| Check | gate_30 → gate_40 | Result |
|---|---|---|
| Sample ratio (50/50) | 44,700 vs 45,489 | ❌ p = 0.009, imbalance is only in players who never reached a gate |
| Duplicates / users in both groups | 0 / 0 | ✅ |
| **7-day retention (primary)** | 19.02% → 18.20% | **−0.82 pp [−1.33, −0.31], p = 0.002** |
| 7-day, players who reached level 30 | 43.88% → 43.00% | −0.87 pp [−1.94, +0.19], p = 0.11 |
| 1-day retention (guardrail) | 44.82% → 44.23% | −0.59 pp [−1.24, +0.06], non-inferiority ❌ (p = 0.11) |
| Bayesian P(gate_40 better), day 7 | | 0.07% |

<p float="left">
<img src="reports/figures/05_retention_by_arm.png" width="49%"/>
<img src="reports/figures/04_peeking_simulation.png" width="49%"/>
</p>

## The calculator (public piece)

**Live: https://ab-test-sample-size-calculator.streamlit.app/**

A Streamlit app anyone can use, with a plain-language explanation next to every number:

* **Plan a test:** users per group and days to run, from baseline, MDE (absolute or relative), α, power, split and daily traffic. Includes a chart of sample size against effect size.
* **What can I detect?:** MDE and power curve for a fixed audience size.
* **Check a result:** lift, CI, p-value, an automatic **SRM check**, a Bayesian probability, and a verdict that says "not significant ≠ no effect" when that applies.
* **How it works:** the concepts, plus a live peeking simulation.

<p float="left">
<img src="docs/app_plan_tab.png" width="49%"/>
<img src="docs/app_check_tab.png" width="49%"/>
</p>

```bash
pip install -r requirements.txt
streamlit run app/streamlit_app.py
```

Deployed on Streamlit Community Cloud from `main`, main file `ab-test-cookie-cats/app/streamlit_app.py`, dependencies from `app/requirements.txt`. Every push to `main` redeploys it.

## Bonus: a real, small experiment

[`telegram_experiment/`](telegram_experiment/) has the design, random assignment script and analysis script for testing two formats of my Mandi price-alert Telegram messages. With a few hundred subscribers the test can only detect very large effects, and the folder shows that honestly with the power calculation. A simulated example (clearly labelled) demonstrates the analysis.

## Repository layout

```
ab-test-cookie-cats/
├── data/cookie_cats.csv             public dataset (90,189 players)
├── src/abtest.py                    statistics toolkit: sample size, power, MDE, SRM, z-test,
│                                    Newcombe CI, bootstrap, permutation, non-inferiority,
│                                    Bayesian, Holm, peeking simulation
├── notebooks/cookie_cats_ab_test.ipynb   full analysis (paired .py via jupytext)
├── reports/01_pre_registration.md   plan written before the results
├── reports/02_decision_memo.md      one-page recommendation
├── reports/figures/                 charts used in the memo and README
├── reports/results.json             every number, machine-readable
├── app/streamlit_app.py             calculator
├── telegram_experiment/             bonus real-world test design and scripts
└── tests/                           pytest: formulas checked against statsmodels, app smoke tests
```

Reproduce everything:

```bash
pip install -r requirements.txt
pytest -q tests
jupytext --to ipynb notebooks/cookie_cats_ab_test.py
jupyter nbconvert --to notebook --execute --inplace notebooks/cookie_cats_ab_test.ipynb
```

## Limits

Day-7 retention is a proxy for long-term value. There is no revenue data, so the trade-off with gate purchases cannot be measured. "Reached level 30" is approximated by 14-day rounds played. The data has no timestamps, so novelty effects and the actual peeking history cannot be examined.
