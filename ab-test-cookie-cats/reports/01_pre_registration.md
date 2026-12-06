# Experiment plan (pre-registration): Cookie Cats first gate, level 30 vs level 40

Written before any treatment-versus-control comparison was computed. The only number used from the data at this stage was the total player count. The baseline rate comes from what is commonly reported for this game's 7-day retention (about 19%). In a company it would come from the last few weeks of dashboard data.

> Honest note: this is a public dataset from a test that already ran, so I could not influence how it was run. Writing the plan first still matters. It fixes the metric, the threshold and the decision rule, so the analysis cannot be bent to fit whatever result shows up.

## 1. Background

Cookie Cats is a mobile puzzle game. At certain levels a gate forces the player to wait or pay before playing on. The first gate sits at level 30. The design team wants to know whether moving it to level 40 keeps more players.

## 2. Hypothesis

* **H0:** moving the first gate to level 40 does not change 7-day retention.
* **H1:** it changes 7-day retention (two-sided, because either direction would change the decision).
* Belief going in: a later gate gives players more uninterrupted play, which could raise retention. A forced break could also stop players burning out early, which would make the earlier gate better. Both are plausible, so the test is two-sided.

## 3. Design

| Item | Choice |
|---|---|
| Unit of randomisation | Player, at install |
| Arms | `gate_30` (control, current game), `gate_40` (treatment) |
| Split | 50 / 50 |
| Population | New installs during the test window |

## 4. Metrics

| Role | Metric | Definition | Why |
|---|---|---|---|
| **Primary** | 7-day retention | Share of players who open the game 7 days after install | Long-term value tracks lasting retention. Day 7 is the earliest reliable signal of it. |
| **Guardrail** | 1-day retention | Share who open the game 1 day after install | Must not get worse. A drop would hurt every later stage of the funnel. |
| Secondary (descriptive only) | Rounds played in first 14 days | `sum_gamerounds` | Engagement context. Heavy-tailed, so compared with medians and a rank test, not means. |

## 5. Smallest effect worth acting on (MDE)

**1.0 percentage point** absolute on 7-day retention (19% to 20%, about 5% relative).

Reasoning: moving a gate costs design and QA time and may change in-app purchase revenue, since gates are a point where players can pay. A change smaller than 1 pp would not cover that. For the guardrail the allowed harm (non-inferiority margin) is also **1.0 pp**.

## 6. Sample size

Two-sided α = 0.05, power = 80%, baseline 19%, MDE 1.0 pp, 1:1 split:

**24,641 players per group** (formula in `src/abtest.py`, checked against statsmodels in `tests/`).

For the guardrail (baseline about 45%, margin 1.0 pp), about 38,900 per group would be needed.

## 7. Analysis plan

1. **Sanity checks first.** SRM chi-square test on group sizes (alarm at p < 0.01). Duplicate rows and user ids. Users in both groups. Missing values. Outliers.
2. **Primary.** Two-proportion z-test, two-sided, α = 0.05. 95% CI for the absolute and relative difference. Cross-check with bootstrap (10,000 resamples) and a permutation test.
3. **Guardrail.** One-sided non-inferiority test with a 1.0 pp margin.
4. **No peeking.** One analysis at the planned size. No early stopping.
5. **Segments.** Only segments the treatment cannot affect. "Reached round 30" qualifies, because the game is identical in both arms before level 30.
6. **Multiple testing.** Holm correction across the metrics reported.

## 8. Decision rule (fixed in advance)

| Outcome | Decision |
|---|---|
| Primary significantly positive, CI lower bound above 0, guardrail passes non-inferiority | **Ship** gate_40 |
| Primary significantly negative | **Don't ship.** Keep gate_30. |
| Primary not significant and test properly powered | **Don't ship.** An effect of 1 pp or more is unlikely. |
| SRM fails | **Investigate before trusting any result.** A rerun may be needed. |
| Guardrail fails non-inferiority | Do not ship on the primary result alone. |
