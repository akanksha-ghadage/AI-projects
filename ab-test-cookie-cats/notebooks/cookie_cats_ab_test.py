# ---
# jupyter:
#   jupytext:
#     text_representation:
#       extension: .py
#       format_name: percent
#   kernelspec:
#     display_name: Python 3
#     language: python
#     name: python3
# ---

# %% [markdown]
# # Cookie Cats: should the first gate move from level 30 to level 40?
#
# **Question.** Cookie Cats is a mobile puzzle game. At certain levels a "gate" makes the player wait or pay before playing on. The team tested moving the first gate from level 30 (`gate_30`, control) to level 40 (`gate_40`, treatment) on about 90,000 new players.
#
# **Answer (short).** Keep the gate at level 30. Moving it to 40 lowered 7-day retention by 0.82 percentage points (19.02% to 18.20%, 95% CI −1.33 to −0.31 pp, p = 0.0016). But the test failed its sample ratio check, and about half of the headline drop sits in players who never reached either gate, which the gate cannot have caused. So the true effect is probably smaller than the headline. The direction holds up in every check, so it is still not worth shipping.
#
# This notebook follows the plan in [`../reports/01_pre_registration.md`](../reports/01_pre_registration.md), which was fixed before any treatment-versus-control numbers were computed.
#
# | Section | What it does |
# |---|---|
# | 1 | Load data, describe it |
# | 2 | Sample size and power: what the test needed versus what it had |
# | 3 | Sanity checks: sample ratio mismatch, duplicates, users in both groups, outliers |
# | 4 | Primary result: 7-day retention, z-test, Wald and Newcombe CIs, bootstrap, permutation test |
# | 5 | Guardrail: 1-day retention, non-inferiority test |
# | 6 | Going deeper: where the SRM comes from, and a triggered analysis on players who reached level 30 |
# | 7 | Cross-checks: Bayesian view, multiple-testing correction, engagement |
# | 8 | Why stopping early is dangerous: an A/A peeking simulation |
# | 9 | Summary table for the decision memo |

# %%
import json
import sys
from pathlib import Path

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from scipy import stats

ROOT = Path.cwd().parent if Path.cwd().name == "notebooks" else Path.cwd()
sys.path.insert(0, str(ROOT / "src"))
import abtest as ab  # noqa: E402

FIG = ROOT / "reports" / "figures"
FIG.mkdir(parents=True, exist_ok=True)

# Chart styling: one categorical colour per arm, recessive grid, text in text inks.
C_CONTROL, C_TREAT = "#257de0", "#f47230"
INK, INK2, GRID = "#191919", "#666666", "#e6e6e6"
plt.rcParams.update({
    "figure.dpi": 110, "savefig.dpi": 200, "savefig.bbox": "tight",
    "axes.edgecolor": GRID, "axes.labelcolor": INK2, "axes.titlecolor": INK,
    "axes.titlesize": 12, "axes.titleweight": "bold", "axes.titlelocation": "left",
    "xtick.color": INK2, "ytick.color": INK2, "axes.grid": True, "grid.color": GRID,
    "grid.linewidth": 0.8, "axes.spines.top": False, "axes.spines.right": False,
    "font.size": 10, "legend.frameon": False,
})

ALPHA, POWER = 0.05, 0.80
RESULTS: dict = {}

# %% [markdown]
# ## 1. Data
#
# One row per player. `version` is the assigned arm, `sum_gamerounds` is rounds played in the first 14 days after install, and `retention_1` / `retention_7` say whether the player came back 1 and 7 days after install.

# %%
df = pd.read_csv(ROOT / "data" / "cookie_cats.csv")
print(df.shape)
df.head()

# %%
df.groupby("version").agg(
    players=("userid", "size"),
    median_rounds=("sum_gamerounds", "median"),
    mean_rounds=("sum_gamerounds", "mean"),
    max_rounds=("sum_gamerounds", "max"),
)

# %% [markdown]
# ## 2. Sample size and power
#
# From the plan: baseline 7-day retention about **19%**, smallest effect worth acting on (MDE) **1.0 percentage point** absolute (about 5% relative), two-sided α = 0.05, power = 80%, 50/50 split.

# %%
P0, MDE = 0.19, 0.010
n_needed, _ = ab.sample_size_per_group(P0, MDE, ALPHA, POWER)
n_c_actual = int((df.version == "gate_30").sum())
n_t_actual = int((df.version == "gate_40").sum())
achieved_power = ab.power_two_proportions(P0, MDE, n_c_actual, n_t_actual, ALPHA)
mde_actual = ab.minimum_detectable_effect(P0, n_c_actual, n_t_actual, ALPHA, POWER)
n_guard, _ = ab.sample_size_per_group(0.45, 0.010, ALPHA, POWER)

print(f"Needed per group for a 1.0 pp change in 7-day retention: {n_needed:,}")
print(f"Actual per group: control {n_c_actual:,}, treatment {n_t_actual:,} "
      f"({n_c_actual / n_needed:.1f}x what was needed)")
print(f"Power at the actual size to detect 1.0 pp: {achieved_power:.1%}")
print(f"Smallest change detectable at 80% power with the actual size: {mde_actual * 100:.2f} pp")
print(f"Needed per group for a 1.0 pp change in 1-day retention (baseline 45%): {n_guard:,}")

RESULTS["power"] = dict(baseline=P0, mde=MDE, n_needed_per_group=n_needed,
                        n_control=n_c_actual, n_treatment=n_t_actual,
                        achieved_power=achieved_power, mde_at_actual_n=mde_actual,
                        n_needed_guardrail=n_guard)

# %% [markdown]
# The test was big enough: about 1.8 times the sample it needed for the primary metric, so a real 1 pp change would have been caught about 97% of the time. The guardrail metric has a higher baseline (45%), so its variance is larger and it needs more players (about 39,000 per group) for the same 1 pp. Even so, the test clears that bar too.
#
# How sample size grows as the effect shrinks is the main thing people underestimate, so here is the curve.

# %%
mdes = np.linspace(0.004, 0.02, 60)
need = [ab.sample_size_per_group(P0, m, ALPHA, POWER)[0] for m in mdes]
ns = np.linspace(2_000, 80_000, 200)
pw = [ab.power_two_proportions(P0, MDE, int(n), int(n), ALPHA) for n in ns]

fig, axes = plt.subplots(1, 2, figsize=(11, 3.8))
ax = axes[0]
ax.plot(mdes * 100, np.array(need) / 1000, color=C_CONTROL, lw=2)
ax.axhline(n_c_actual / 1000, color=INK2, lw=1, ls="--")
ax.text(1.95, n_c_actual / 1000 - 4, "actual test size (44.7K)", ha="right", va="top", color=INK2, fontsize=9)
ax.scatter([MDE * 100], [n_needed / 1000], s=40, color=C_CONTROL, zorder=3, edgecolor="white", lw=2)
ax.annotate(f"planned MDE 1.0 pp\nneeds {n_needed / 1000:.1f}K per group", (MDE * 100, n_needed / 1000),
            xytext=(12, 40), textcoords="offset points", color=INK, fontsize=9)
ax.set(xlabel="Smallest change to detect (percentage points)", ylabel="Players per group (thousands)",
       title="Halving the effect size quadruples the sample", ylim=(0, 200))

ax = axes[1]
ax.plot(ns / 1000, np.array(pw) * 100, color=C_CONTROL, lw=2)
ax.axhline(80, color=INK2, lw=1, ls="--")
ax.text(79, 82, "80% target", ha="right", color=INK2, fontsize=9)
ax.axvline(n_c_actual / 1000, color=INK2, lw=1, ls=":")
ax.text(n_c_actual / 1000 + 1, 20, f"actual size:\n{achieved_power:.0%} power", color=INK, fontsize=9)
ax.set(xlabel="Players per group (thousands)", ylabel="Power (%)",
       title="Power to detect a 1.0 pp change", ylim=(0, 102))
fig.savefig(FIG / "01_power_curves.png")
plt.show()

# %% [markdown]
# ## 3. Sanity checks
#
# These come before results because if the split is broken, the comparison is not fair and the p-value means nothing.
#
# ### 3a. Sample ratio mismatch (SRM)
#
# Players were meant to be split 50/50. A chi-square goodness-of-fit test asks whether the counts we got are plausible under that split. The usual industry threshold for an SRM alarm is p < 0.01, because this check runs on every test and false alarms add up.

# %%
chi2, p_srm = ab.srm_test([n_c_actual, n_t_actual])
share_t = n_t_actual / (n_c_actual + n_t_actual)
print(f"control {n_c_actual:,} vs treatment {n_t_actual:,}  -> treatment share {share_t:.2%}")
print(f"chi-square = {chi2:.2f}, p = {p_srm:.4f}")
RESULTS["srm"] = dict(chi2=chi2, p=p_srm, treatment_share=share_t)

# %% [markdown]
# **SRM detected (p = 0.0086).** The gap is 789 players, or 0.9% of the treatment group. That sounds small, but with 90,000 players a fair coin almost never drifts this far. Most published analyses of this dataset skip this step. Section 6 digs into where the extra players come from.
#
# ### 3b. Duplicates and players in both groups

# %%
dupe_rows = int(df.duplicated().sum())
dupe_ids = int(df.userid.duplicated().sum())
both_groups = int((df.groupby("userid").version.nunique() > 1).sum())
missing = int(df.isna().sum().sum())
print(f"duplicate rows: {dupe_rows}, duplicate user ids: {dupe_ids}, "
      f"users in both groups: {both_groups}, missing values: {missing}")
RESULTS["integrity"] = dict(duplicate_rows=dupe_rows, duplicate_ids=dupe_ids,
                            users_in_both_groups=both_groups, missing=missing)

# %% [markdown]
# Clean on all four. In a real company's raw event logs this check usually finds something (reinstalls, users switching devices). Here the data has already been reduced to one row per player, so the dedup was probably done upstream. That is worth asking about rather than assuming.
#
# ### 3c. Outliers and impossible values

# %%
print(df.sum_gamerounds.describe(percentiles=[0.5, 0.9, 0.99, 0.999]).round(1))
print("\nTop 5 players by rounds:")
print(df.nlargest(5, "sum_gamerounds")[["userid", "version", "sum_gamerounds"]].to_string(index=False))
zero = df.groupby("version").sum_gamerounds.apply(lambda s: (s == 0).mean())
print("\nShare who installed but never played a round:\n", zero.round(4))
r7_not_r1 = int((df.retention_7 & ~df.retention_1).sum())
print(f"\nPlayers retained on day 7 but not day 1: {r7_not_r1:,} (valid: they skipped day 1)")

# %% [markdown]
# One `gate_30` player logged 49,854 rounds in 14 days, about 2.5 rounds per minute for 14 days without sleep. That is almost certainly a bot or a logging error. It does not touch the retention metrics, which are yes/no, but it would distort any comparison of average rounds played, so section 7 uses medians and a rank test for engagement. About 4.4% of players installed and never played. They are kept, because dropping them is a filter that could differ by arm.
#
# ## 4. Primary metric: 7-day retention

# %%
def arm_counts(data: pd.DataFrame, metric: str):
    c = data[data.version == "gate_30"][metric]
    t = data[data.version == "gate_40"][metric]
    return int(c.sum()), len(c), int(t.sum()), len(t)

x_c, n_c, x_t, n_t = arm_counts(df, "retention_7")
r7 = ab.two_proportion_test(x_c, n_c, x_t, n_t)
nc_lo, nc_hi = ab.newcombe_ci(x_c, n_c, x_t, n_t)
print(f"gate_30: {r7.p_c:.2%}   gate_40: {r7.p_t:.2%}")
print(f"Absolute lift: {r7.diff * 100:+.2f} pp, 95% Wald CI [{r7.ci_low * 100:+.2f}, {r7.ci_high * 100:+.2f}] pp")
print(f"                       95% Newcombe CI [{nc_lo * 100:+.2f}, {nc_hi * 100:+.2f}] pp")
print(f"Relative lift: {r7.rel_lift:+.2%}, 95% CI [{r7.rel_ci_low:+.2%}, {r7.rel_ci_high:+.2%}]")
print(f"Two-proportion z-test: z = {r7.z:.2f}, p = {r7.p_value:.4f}")

# %% [markdown]
# Cross-check with methods that make no normal-approximation assumption: a bootstrap (resample each arm 10,000 times) and a permutation test (shuffle the arm labels and see how often a gap this large appears by chance).

# %%
y_c = df.loc[df.version == "gate_30", "retention_7"].astype(int).to_numpy()
y_t = df.loc[df.version == "gate_40", "retention_7"].astype(int).to_numpy()
boot7 = ab.bootstrap_diff(y_c, y_t, n_boot=10_000, seed=42)
b_lo, b_hi = np.percentile(boot7, [2.5, 97.5])
p_boot_neg = (boot7 < 0).mean()
p_perm = ab.permutation_pvalue(y_c, y_t, n_perm=5_000)
print(f"Bootstrap 95% CI: [{b_lo * 100:+.2f}, {b_hi * 100:+.2f}] pp; share of resamples below 0: {p_boot_neg:.2%}")
print(f"Permutation test p-value (5,000 shuffles): {p_perm:.4f}")

RESULTS["retention_7"] = dict(**r7.as_dict(), newcombe_ci=(nc_lo, nc_hi),
                              bootstrap_ci=(float(b_lo), float(b_hi)), permutation_p=p_perm)

# %%
fig, ax = plt.subplots(figsize=(8, 3.6))
ax.hist(boot7 * 100, bins=60, color=C_TREAT, alpha=0.85, edgecolor="white", linewidth=0.5)
for v in (b_lo, b_hi):
    ax.axvline(v * 100, color=INK, lw=1, ls="--")
ax.axvline(0, color=INK2, lw=1.5)
ax.text(-0.03, ax.get_ylim()[1] * 0.9, "no effect", color=INK2, fontsize=9, ha="right")
ax.text(b_lo * 100, ax.get_ylim()[1] * 0.97, f"95% CI\n{b_lo * 100:.2f} to {b_hi * 100:.2f} pp",
        color=INK, fontsize=9, va="top", ha="right")
ax.set(xlabel="gate_40 minus gate_30, 7-day retention (percentage points)", ylabel="Bootstrap resamples",
       title=f"Only {int((boot7 >= 0).sum())} of 10,000 bootstrap resamples show gate_40 ahead")
ax.grid(axis="x", visible=False)
fig.savefig(FIG / "02_bootstrap_retention7.png")
plt.show()

# %% [markdown]
# All three methods agree: 7-day retention is about 0.8 pp lower with the gate at 40, and the interval excludes zero. Note that the observed effect (−0.82 pp) is smaller than the planned MDE (1.0 pp) yet still significant, because the test was larger than needed. Significant does not mean big enough to matter. Here, though, the effect is in the bad direction, so the question is only "is it really negative?", and the answer is yes, with the caveats in section 6.
#
# ## 5. Guardrail: 1-day retention
#
# For the guardrail the question is not "is there a difference?" but "can we rule out that the change made it worse by more than the allowed margin?". The plan sets that margin at 1.0 pp. This is a one-sided **non-inferiority** test.

# %%
g = arm_counts(df, "retention_1")
r1 = ab.two_proportion_test(*g)
z_ni, p_ni = ab.non_inferiority_test(*g, margin=0.01)
print(f"gate_30: {r1.p_c:.2%}   gate_40: {r1.p_t:.2%}   diff {r1.diff * 100:+.2f} pp "
      f"[{r1.ci_low * 100:+.2f}, {r1.ci_high * 100:+.2f}]  two-sided p = {r1.p_value:.3f}")
print(f"Non-inferiority (margin 1.0 pp): z = {z_ni:.2f}, one-sided p = {p_ni:.3f}")
RESULTS["retention_1"] = dict(**r1.as_dict(), noninf_margin=0.01, noninf_z=z_ni, noninf_p=p_ni)

# %% [markdown]
# A naive reading says "1-day retention: not significant (p = 0.074), so no harm". That is the classic mistake of treating absence of evidence as evidence of absence. The non-inferiority test says the opposite: we **cannot** rule out that gate_40 cuts 1-day retention by more than 1 pp (p = 0.11, and the lower end of the CI is −1.24 pp). So the guardrail does not pass either.
#
# ## 6. Going deeper: where does the SRM come from?
#
# The key fact about this game: **until level 30, both arms play exactly the same game.** A player who never reaches round 30 never meets either gate. So:
#
# * Whether a player reaches round 30 cannot be affected by the treatment. That makes it a valid way to split players, unlike most "post-treatment" segments.
# * Among players who stop before round 30, the arms should look identical, in both headcount and retention. Any gap there is not caused by the gate.
#
# (Strictly, `sum_gamerounds` is a 14-day total, not "highest level reached", so round 30 is a proxy for reaching the gate. It is the best proxy in this data.)

# %%
df["reached_30"] = np.where(df.sum_gamerounds >= 30, "reached round 30", "stopped before round 30")
seg = (df.groupby(["reached_30", "version"])
         .agg(players=("userid", "size"), ret1=("retention_1", "mean"), ret7=("retention_7", "mean"))
         .unstack("version"))
print(seg.round(4))

srm_rows = []
for name, part in df.groupby("reached_30"):
    nc_, nt_ = (part.version == "gate_30").sum(), (part.version == "gate_40").sum()
    _, p_ = ab.srm_test([nc_, nt_])
    srm_rows.append(dict(segment=name, gate_30=nc_, gate_40=nt_, gap=nt_ - nc_, srm_p=p_))
srm_seg = pd.DataFrame(srm_rows)
print("\n", srm_seg.to_string(index=False))

# %% [markdown]
# This is the most useful finding in the analysis:
#
# * **All of the imbalance is among players who stopped before round 30.** gate_40 has 832 more of them (SRM p = 0.0005). Among players who reached round 30 the split is almost exactly 50/50 (16,656 vs 16,613, p = 0.81).
# * These are the players the gate cannot touch. So the extra gate_40 players come from something in assignment or logging (for example, a bug that drops some early-quitting control players, or a platform or install source sent more to one arm), not from the gate itself.
# * Those extra players are low-retention players (about 4% 7-day retention, against about 44% for players who reached round 30). Having more of them in gate_40 pulls its average down, which **biases the headline against gate_40.**
#
# So how much of the −0.82 pp is real? Two estimates:

# %%
rows = []
for label, part in [("All players (headline)", df),
                    ("Reached round 30 (exposed to a gate)", df[df.sum_gamerounds >= 30]),
                    ("Stopped before round 30 (never saw a gate)", df[df.sum_gamerounds < 30])]:
    r = ab.two_proportion_test(*arm_counts(part, "retention_7"))
    rows.append(dict(population=label, n=len(part), gate_30=r.p_c, gate_40=r.p_t, diff_pp=r.diff * 100,
                     ci_low_pp=r.ci_low * 100, ci_high_pp=r.ci_high * 100, p_value=r.p_value))
forest = pd.DataFrame(rows)
print(forest.round(4).to_string(index=False))

# Re-weight: what would the headline be if both arms had the same mix of early quitters?
trig = forest.iloc[1]
share_exposed = (df.sum_gamerounds >= 30).mean()
diluted = trig.diff_pp * share_exposed
print(f"\nTriggered effect diluted to all players (x {share_exposed:.1%} exposed): {diluted:+.2f} pp")

# Mix-adjusted headline: standardise both arms to the pooled segment mix
mix = df.reached_30.value_counts(normalize=True)
std_rates = {v: sum(mix[s] * df[(df.version == v) & (df.reached_30 == s)].retention_7.mean() for s in mix.index)
             for v in ["gate_30", "gate_40"]}
mix_adj = (std_rates["gate_40"] - std_rates["gate_30"]) * 100
print(f"Mix-adjusted headline (same segment mix in both arms): {mix_adj:+.2f} pp")

RESULTS["deep_dive"] = dict(srm_by_segment=srm_seg.to_dict("records"), forest=forest.to_dict("records"),
                            share_exposed=share_exposed, triggered_diluted_pp=diluted,
                            mix_adjusted_pp=mix_adj)

# %%
fig, ax = plt.subplots(figsize=(8.5, 3.2))
ypos = np.arange(len(forest))[::-1]
for y, (_, r) in zip(ypos, forest.iterrows()):
    ax.plot([r.ci_low_pp, r.ci_high_pp], [y, y], color=C_TREAT, lw=2, solid_capstyle="round")
    ax.scatter(r.diff_pp, y, s=60, color=C_TREAT, edgecolor="white", linewidth=2, zorder=3)
    ax.text(r.ci_high_pp + 0.08, y, f"{r.diff_pp:+.2f} pp  (p = {r.p_value:.3f})", va="center",
            color=INK, fontsize=9)
ax.axvline(0, color=INK2, lw=1.2)
ax.set_yticks(ypos, [f"{p}\nn = {n:,}" for p, n in zip(forest.population, forest.n)])
ax.set(xlabel="gate_40 minus gate_30, 7-day retention (pp, 95% CI)", xlim=(-2.3, 1.6),
       title="Same direction everywhere, but half the headline sits where no gate exists")
ax.grid(axis="y", visible=False)
fig.savefig(FIG / "03_forest_triggered.png")
plt.show()

# %% [markdown]
# Reading the forest plot:
#
# * Among players who actually reached the gate, gate_40 is again lower (−0.87 pp), but with only 33,000 players and a much higher baseline the CI now crosses zero (p = 0.11).
# * Players who never saw a gate show a −0.33 pp gap that sits right on the edge of significance (p ≈ 0.05). The gate cannot cause that, so it is a measure of how unequal the two groups were to begin with.
# * If the gate's effect only reaches exposed players, the honest whole-population estimate is about **−0.32 pp** (−0.87 × 37%), less than half the −0.82 pp headline. Re-weighting both arms to the same mix of early quitters gives −0.53 pp. Both are well short of the headline, so a fair range for the true effect is roughly −0.3 to −0.5 pp.
#
# Conclusion: gate_40 probably does hurt 7-day retention a little, but the clean headline number overstates it, and this test alone cannot pin the size down. That changes the memo: "don't ship" holds, but the confidence comes with a caveat and a follow-up.
#
# ## 7. Cross-checks
#
# ### 7a. Bayesian view
#
# Same data, different question: given what we saw, how likely is it that gate_40 is better, and how much do we lose on average if we pick wrong? (Beta(1,1) priors.)

# %%
bayes = {m: ab.bayes_beta_binomial(*arm_counts(df, m)) for m in ["retention_1", "retention_7"]}
for m, b in bayes.items():
    print(f"{m}: P(gate_40 better) = {b['p_treatment_better']:.2%}; expected loss if we ship gate_40 = "
          f"{b['expected_loss_ship_treatment'] * 100:.3f} pp, if we keep gate_30 = "
          f"{b['expected_loss_keep_control'] * 100:.4f} pp")
RESULTS["bayes"] = bayes

# %% [markdown]
# There is a 99.9% chance that gate_40 has lower 7-day retention, and keeping gate_30 has close to zero expected loss. Product managers usually find this framing easier than p-values.
#
# ### 7b. Multiple testing
#
# We looked at two retention metrics plus a segment cut. With several looks, one will sometimes come up "significant" by luck. Holm's correction controls that.

# %%
fam = {"retention_7 (all)": r7.p_value, "retention_1 (all)": r1.p_value,
       "retention_7 (reached 30)": forest.p_value[1]}
holm = dict(zip(fam, ab.holm_adjust(list(fam.values()))))
print(pd.DataFrame({"raw p": fam, "Holm-adjusted p": holm}).round(4))
RESULTS["holm"] = holm

# %% [markdown]
# The primary result survives the correction (adjusted p ≈ 0.005).
#
# ### 7c. Engagement: rounds played
#
# Rounds played are heavily skewed (median 16, max 49,854), so a t-test on means is the wrong tool. A Mann-Whitney U test compares the whole distribution, and a bootstrap of the median gives an interval.

# %%
rc = df.loc[df.version == "gate_30", "sum_gamerounds"].to_numpy()
rt = df.loc[df.version == "gate_40", "sum_gamerounds"].to_numpy()
u, p_mw = stats.mannwhitneyu(rt, rc, alternative="two-sided")
bmed = ab.bootstrap_diff(rc, rt, n_boot=2_000, seed=3, stat=np.median)
print(f"Median rounds: gate_30 {np.median(rc):.0f}, gate_40 {np.median(rt):.0f}; Mann-Whitney p = {p_mw:.3f}")
print(f"Bootstrap 95% CI for difference in medians: {np.percentile(bmed, [2.5, 97.5])}")
print(f"Mean with the 49,854-round player: {rc.mean():.2f}; without: {np.sort(rc)[:-1].mean():.2f}")
RESULTS["engagement"] = dict(median_c=float(np.median(rc)), median_t=float(np.median(rt)), mannwhitney_p=p_mw)

# %% [markdown]
# Medians are 17 against 16 rounds and the rank test is borderline (p = 0.05), so any difference in early play is tiny. Part of it is expected anyway, because the SRM put extra early quitters into gate_40. The gate mainly changed *who comes back after a week*. One common explanation in game design: an earlier forced break stops players burning out on the game in the first sessions, so they are more likely to return. This data cannot prove that mechanism, but it is a useful hypothesis for the next test.
#
# ## 8. Why stopping early is dangerous
#
# This dataset has no timestamps, so we cannot replay the test day by day. Instead, simulate **A/A tests** (both arms identical, 19% retention, 45,000 players per arm) and check the p-value after every batch of new players, stopping the first time p < 0.05. Every "win" is a false positive by construction.

# %%
looks_grid = [1, 2, 5, 10, 20, 50]
peek = [ab.simulate_peeking(0.19, 45_000, k, n_sims=1_000, seed=k) for k in looks_grid]
peek_df = pd.DataFrame(peek)
print(peek_df)
RESULTS["peeking"] = peek_df.to_dict("records")

fig, ax = plt.subplots(figsize=(8, 3.6))
ax.plot(peek_df.looks, peek_df.fpr_peeking * 100, color=C_TREAT, lw=2, marker="o", ms=7,
        markeredgecolor="white", markeredgewidth=2)
ax.axhline(5, color=INK2, lw=1, ls="--")
ax.text(50, 6, "5% promised by α = 0.05", ha="right", color=INK2, fontsize=9)
for _, r in peek_df.iterrows():
    if r.looks in (1, 10, 50):
        ax.annotate(f"{r.fpr_peeking:.0%}", (r.looks, r.fpr_peeking * 100), xytext=(0, 9),
                    textcoords="offset points", ha="center", color=INK, fontsize=9)
ax.set(xscale="log", xlabel="Number of times the p-value is checked (log scale)",
       ylabel="False positive rate (%)", ylim=(0, max(peek_df.fpr_peeking * 100) + 8),
       title="Checking daily and stopping at the first p < 0.05 multiplies false wins")
ax.set_xticks(looks_grid, [str(x) for x in looks_grid])
fig.savefig(FIG / "04_peeking_simulation.png")
plt.show()

# %% [markdown]
# Checking once gives the promised 5% false positive rate. Checking 20 times and stopping at the first "significant" result pushes it to about 25%, and checking 50 times pushes it to about 35%. That is how teams ship "winners" that were noise. The fixes: fix the sample size up front and look once (what this plan did), or use a method built for repeated looks (sequential tests with alpha spending, such as O'Brien-Fleming boundaries, or always-valid p-values).
#
# ## 9. Summary for the memo

# %%
fig, axes = plt.subplots(1, 2, figsize=(10, 3.4), sharey=False)
for ax, m, title in [(axes[0], "retention_1", "1-day retention (guardrail)"),
                     (axes[1], "retention_7", "7-day retention (primary)")]:
    for i, (v, col) in enumerate([("gate_30", C_CONTROL), ("gate_40", C_TREAT)]):
        s = df.loc[df.version == v, m]
        p_, se = s.mean(), s.std(ddof=1) / np.sqrt(len(s))
        ax.errorbar(i, p_ * 100, yerr=1.96 * se * 100, fmt="o", color=col, ms=9, capsize=0, lw=2,
                    markeredgecolor="white", markeredgewidth=2)
        ax.text(i + 0.08, p_ * 100, f"{p_:.2%}", va="center", color=INK, fontsize=10)
    ax.set_xticks([0, 1], ["gate_30\n(control)", "gate_40\n(treatment)"])
    ax.set_xlim(-0.5, 1.6)
    ax.set(title=title, ylabel="Players retained (%, 95% CI)")
    ax.grid(axis="x", visible=False)
fig.suptitle("Both retention metrics are lower with the gate at level 40", x=0.01, ha="left",
             fontweight="bold", color=INK)
fig.tight_layout()
fig.savefig(FIG / "05_retention_by_arm.png")
plt.show()

# %%
summary = pd.DataFrame([
    ["SRM (50/50 split)", f"{n_c_actual:,} vs {n_t_actual:,}", f"p = {p_srm:.4f}", "FAIL: imbalance, all in players who never reached a gate"],
    ["Duplicates / both groups", "0 / 0", "", "Pass"],
    ["7-day retention (primary)", f"{r7.p_c:.2%} → {r7.p_t:.2%}",
     f"{r7.diff * 100:+.2f} pp [{r7.ci_low * 100:+.2f}, {r7.ci_high * 100:+.2f}], p = {r7.p_value:.4f}", "Worse"],
    ["7-day, reached round 30", f"{forest.gate_30[1]:.2%} → {forest.gate_40[1]:.2%}",
     f"{forest.diff_pp[1]:+.2f} pp [{forest.ci_low_pp[1]:+.2f}, {forest.ci_high_pp[1]:+.2f}], p = {forest.p_value[1]:.3f}", "Same direction, not significant"],
    ["1-day retention (guardrail)", f"{r1.p_c:.2%} → {r1.p_t:.2%}",
     f"{r1.diff * 100:+.2f} pp [{r1.ci_low * 100:+.2f}, {r1.ci_high * 100:+.2f}], non-inferiority p = {p_ni:.2f}", "Cannot rule out harm"],
    ["P(gate_40 better), 7-day", f"{bayes['retention_7']['p_treatment_better']:.2%}", "", "Bayesian cross-check agrees"],
], columns=["Check", "gate_30 → gate_40", "Estimate", "Verdict"])
print(summary.to_string(index=False))


def _clean(o):
    if isinstance(o, dict):
        return {k: _clean(v) for k, v in o.items()}
    if isinstance(o, (list, tuple)):
        return [_clean(v) for v in o]
    if isinstance(o, (np.integer,)):
        return int(o)
    if isinstance(o, (np.floating,)):
        return float(o)
    return o


(ROOT / "reports" / "results.json").write_text(json.dumps(_clean(RESULTS), indent=2))
summary
