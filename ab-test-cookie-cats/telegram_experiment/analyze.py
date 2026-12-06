"""Analyse the Telegram alert-format experiment.

Input: a send log, one row per alert sent to one subscriber:
    subscriber_id, variant (A/B), sent_at (ISO date), clicked (0/1)

Clicks must be measured per subscriber (for example a per-subscriber deep link or a
UTM tag that includes the variant and the alert id), otherwise per-variant counts are
the best you can do and the per-subscriber analysis below is not possible.

Reports:
  1. Sample ratio check on subscribers.
  2. PRIMARY: share of subscribers who clicked at least once (one row per subscriber,
     so observations are independent). Fisher's exact test plus z-test and CI.
  3. SECONDARY: clicks per alert sent, with a cluster bootstrap that resamples
     subscribers (alerts from one person are correlated, so a naive per-alert test
     would overstate confidence).
  4. Power: what this sample could and could not detect.

Usage:
    python telegram_experiment/analyze.py send_log.csv [--mde-pp 5]
"""
import argparse
import sys
from pathlib import Path

import numpy as np
import pandas as pd
from scipy import stats

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
import abtest as ab  # noqa: E402


def analyse(log: pd.DataFrame, mde_pp: float = 5.0, n_boot: int = 5000, seed: int = 0) -> dict:
    log = log.copy()
    log["clicked"] = log.clicked.astype(int)
    mixed = log.groupby("subscriber_id").variant.nunique()
    if (mixed > 1).any():
        raise ValueError(f"{int((mixed > 1).sum())} subscribers received both variants; fix the assignment first")

    per_sub = log.groupby(["subscriber_id", "variant"]).agg(alerts=("clicked", "size"), clicks=("clicked", "sum"))
    per_sub = per_sub.reset_index()
    per_sub["any_click"] = (per_sub.clicks > 0).astype(int)

    a, b = per_sub[per_sub.variant == "A"], per_sub[per_sub.variant == "B"]
    out: dict = {"subscribers": {"A": len(a), "B": len(b)}, "alerts": {"A": int(a.alerts.sum()), "B": int(b.alerts.sum())}}
    out["srm_p"] = ab.srm_test([len(a), len(b)])[1]

    xa, xb = int(a.any_click.sum()), int(b.any_click.sum())
    r = ab.two_proportion_test(xa, len(a), xb, len(b))
    lo, hi = ab.newcombe_ci(xa, len(a), xb, len(b))
    _, p_fisher = stats.fisher_exact([[xb, len(b) - xb], [xa, len(a) - xa]])
    out["primary"] = dict(rate_A=r.p_c, rate_B=r.p_t, diff=r.diff, ci=(lo, hi), p_z=r.p_value, p_fisher=p_fisher)

    # secondary: clicks per alert, cluster bootstrap over subscribers
    rng = np.random.default_rng(seed)
    def ctr(df):
        return df.clicks.sum() / df.alerts.sum()
    boots = np.empty(n_boot)
    av, bv = a[["clicks", "alerts"]].to_numpy(), b[["clicks", "alerts"]].to_numpy()
    for i in range(n_boot):
        sa = av[rng.integers(0, len(av), len(av))].sum(0)
        sb = bv[rng.integers(0, len(bv), len(bv))].sum(0)
        boots[i] = sb[0] / sb[1] - sa[0] / sa[1]
    out["secondary"] = dict(ctr_A=ctr(a), ctr_B=ctr(b), diff=ctr(b) - ctr(a),
                            ci=tuple(np.percentile(boots, [2.5, 97.5])))

    base = max(min(r.p_c, 0.99), 0.01)
    out["power"] = dict(
        mde_at_this_size=ab.minimum_detectable_effect(base, len(a), len(b)),
        power_for_target=ab.power_two_proportions(base, mde_pp / 100, len(a), len(b)),
        target_mde=mde_pp / 100,
        n_needed_per_group=ab.sample_size_per_group(base, mde_pp / 100)[0],
    )
    return out


def report(o: dict) -> str:
    p, s, w = o["primary"], o["secondary"], o["power"]
    lines = [
        f"Subscribers: A = {o['subscribers']['A']}, B = {o['subscribers']['B']} (split check p = {o['srm_p']:.2f})",
        f"Alerts sent: A = {o['alerts']['A']}, B = {o['alerts']['B']}",
        "",
        "PRIMARY - subscribers who clicked at least once",
        f"  A {p['rate_A']:.1%}   B {p['rate_B']:.1%}   diff {p['diff'] * 100:+.1f} pp "
        f"(95% CI {p['ci'][0] * 100:+.1f} to {p['ci'][1] * 100:+.1f} pp)",
        f"  Fisher exact p = {p['p_fisher']:.3f}, z-test p = {p['p_z']:.3f}",
        "",
        "SECONDARY - clicks per alert (cluster bootstrap over subscribers)",
        f"  A {s['ctr_A']:.1%}   B {s['ctr_B']:.1%}   diff {s['diff'] * 100:+.1f} pp "
        f"(95% CI {s['ci'][0] * 100:+.1f} to {s['ci'][1] * 100:+.1f} pp)",
        "",
        "POWER",
        f"  With this many subscribers the test could reliably detect only a change of "
        f"{w['mde_at_this_size'] * 100:.1f} pp or more.",
        f"  Chance of detecting the {w['target_mde'] * 100:.0f} pp change we care about: {w['power_for_target']:.0%}.",
        f"  Subscribers needed per group for 80% power at {w['target_mde'] * 100:.0f} pp: {w['n_needed_per_group']:,}.",
    ]
    if w["power_for_target"] < 0.8:
        lines += ["", "  -> Underpowered. A 'not significant' result here does NOT show the formats perform the same."]
    return "\n".join(lines)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("send_log")
    ap.add_argument("--mde-pp", type=float, default=5.0, help="Smallest change worth acting on, in percentage points")
    args = ap.parse_args()
    print(report(analyse(pd.read_csv(args.send_log), args.mde_pp)))
