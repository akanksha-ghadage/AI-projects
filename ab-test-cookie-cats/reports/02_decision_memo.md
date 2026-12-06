# Decision memo: keep the first gate at level 30

**To:** Cookie Cats product and design leads · **Re:** Test moving the first gate from level 30 to level 40 · **Players:** 90,189 new installs

## Recommendation

**Don't ship gate_40. Keep the gate at level 30.** Before running the next gate test, fix the assignment problem described below.

## What we found

| | gate_30 (now) | gate_40 (test) | Difference (95% CI) |
|---|---|---|---|
| **7-day retention (primary)** | 19.02% | 18.20% | **−0.82 pp** (−1.33 to −0.31), p = 0.002 |
| 1-day retention (guardrail) | 44.82% | 44.23% | −0.59 pp (−1.24 to +0.06), p = 0.07 |
| 7-day retention, players who reached level 30 | 43.88% | 43.00% | −0.87 pp (−1.94 to +0.19), p = 0.11 |

* **Moving the gate later made retention worse, not better.** Every method agrees on the direction: z-test, bootstrap, permutation test and a Bayesian model (99.9% probability that gate_40 is worse on day 7).
* **The guardrail does not pass.** We cannot rule out that gate_40 cuts next-day retention by more than our 1 pp limit.
* The test was big enough. It had 1.8 times the planned sample, enough to detect a 0.74 pp change.

## Why the headline number is probably too big

The split was not 50/50 as designed. gate_40 got 789 more players, which would happen by chance less than 1 time in 100 (sample ratio mismatch, p = 0.009).

**All of the extra players are people who quit before level 30**, so they never saw either gate. Among players who reached level 30, the split is a near-perfect 50/50. Early quitters rarely come back (4% day-7 retention), so the extras drag gate_40's average down for reasons unrelated to the gate.

Correcting for this, the real effect is probably **−0.3 to −0.5 pp**, not −0.8 pp. That is still negative and still no reason to ship. It does mean we should not quote "−0.8 pp" or "−4%" in planning.

## Trade-offs

* **Retention vs revenue.** Gates are a point where players can pay. This data has no revenue, so we cannot say whether gate_40 changes purchases. If revenue at the gate turns out to matter more than a fraction of a point of retention, that needs its own test with revenue tracked.
* **Cost of being wrong.** Keeping gate_30 costs almost nothing if the truth is "no effect" (expected loss about 0.00 pp). Shipping gate_40 costs about 0.8 pp of day-7 retention in expectation. The two risks are lopsided.

## Limits of this result

1. **Assignment problem (SRM).** Until it is explained, the exact size of the effect is uncertain. The direction is consistent across every cut.
2. **Short horizon.** Day 7 is a proxy. We do not see 30-day retention, lifetime value or purchases.
3. **New players only.** Existing players who already passed level 30 are unaffected and were not studied.
4. **One game, one period.** Results may not carry over to other gate levels (for example 35) or other seasons.
5. **"Reached level 30" uses a proxy.** We have total rounds played in 14 days, not the highest level reached.

## Next steps

1. **Engineering (this week):** find why early-quitting players are over-counted in gate_40. Check the assignment service, install-source routing and the event logging for players who quit in the first session.
2. **Analytics:** add an automatic SRM check to the experiment dashboard, alerting at p < 0.01, so this is caught while a test runs.
3. **If design still wants a later gate:** rerun with the fix in place. Analyse players who reach level 30 as the main population, add revenue per player as a second guardrail, and fix the sample size in advance. Detecting a 1.2 pp change at the 44% baseline of exposed players needs about 26,800 exposed players per group, roughly 1.6 times what this test had, so plan for a longer run.
