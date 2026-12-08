"""Daily rupee exchange-rate watch.

Source: FBIL reference rates (the official INR rates RBI used to publish), read from the free
Frankfurter API. A move is unusual when it is far from the recent run of daily moves, measured
with a robust z-score (median and MAD of the previous 60 moves), so one past shock doesn't hide
the next one. Every sentence in the summary is built from the numbers; no AI writes it.

    python -m src.fx            fetch new rates, update data/fx/, print the summary
    python -m src.fx --offline  recompute from the saved CSV only
"""

from __future__ import annotations

import argparse
import json
import math
import os
import sys
from datetime import date, timedelta
from pathlib import Path
from urllib.request import Request, urlopen

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
FX_DIR = ROOT / "data" / "fx"
RATES = FX_DIR / "fbil_rates.csv"
ANOMALIES = FX_DIR / "anomalies.csv"
SUMMARY = FX_DIR / "latest_summary.md"
API = "https://api.frankfurter.dev/v2/rates"
CURRENCIES = ["USD", "EUR", "GBP", "JPY"]
WINDOW = 60  # previous daily moves used as the yardstick (about three months of trading days)
Z_WATCH, Z_ALERT = 3.0, 4.0
# A move must also be big enough to matter: in calm spells a 0.2% move can score z > 4.
MIN_MOVE_WATCH, MIN_MOVE_ALERT = 0.3, 0.5
STALE_BUSINESS_DAYS = 3


def fetch(start: str, currencies=CURRENCIES) -> pd.DataFrame:
    rows = []
    for c in currencies:
        url = f"{API}?base={c}&quotes=INR&providers=fbil&from={start}"
        with urlopen(Request(url, headers={"User-Agent": "credit-pulse-india"}), timeout=30) as resp:
            rows += [{"date": r["date"], "currency": c, "inr_per_unit": r["rate"]} for r in json.load(resp)]
    return pd.DataFrame(rows, columns=["date", "currency", "inr_per_unit"])


def merge(old: pd.DataFrame, new: pd.DataFrame) -> pd.DataFrame:
    """New rows win, so a corrected rate replaces the old one."""
    out = pd.concat([old, new]).drop_duplicates(["date", "currency"], keep="last")
    return out.sort_values(["currency", "date"]).reset_index(drop=True)


def detect(rates: pd.DataFrame, window: int = WINDOW) -> pd.DataFrame:
    """One row per currency and day with the % move and its robust z-score against the
    previous `window` moves. level is normal, watch (|z| >= 3 and move >= 0.3%) or alert
    (|z| >= 4 and move >= 0.5%)."""
    out = []
    for cur, g in rates.sort_values("date").groupby("currency"):
        g = g.copy()
        g["move_pct"] = g["inr_per_unit"].pct_change() * 100
        r = g["inr_per_unit"].apply(math.log).diff()
        med = r.shift(1).rolling(window, min_periods=window // 2).median()
        mad = (r.shift(1) - med).abs().rolling(window, min_periods=window // 2).median()
        scale = (1.4826 * mad).where(lambda s: s > 0)
        g["z"] = (r - med) / scale
        hi = g["inr_per_unit"].shift(1).rolling(250, min_periods=200).max()
        lo = g["inr_per_unit"].shift(1).rolling(250, min_periods=200).min()
        g["record"] = None
        g.loc[g["inr_per_unit"] > hi, "record"] = "52-week high"
        g.loc[g["inr_per_unit"] < lo, "record"] = "52-week low"
        out.append(g)
    res = pd.concat(out)
    res["level"] = "normal"
    size = res["move_pct"].abs()
    res.loc[(res["z"].abs() >= Z_WATCH) & (size >= MIN_MOVE_WATCH), "level"] = "watch"
    res.loc[(res["z"].abs() >= Z_ALERT) & (size >= MIN_MOVE_ALERT), "level"] = "alert"
    return res.sort_values(["date", "currency"]).reset_index(drop=True)


def business_days_between(a: date, b: date) -> int:
    days, d = 0, a
    while d < b:
        d += timedelta(days=1)
        days += d.weekday() < 5
    return days


def checks(rates: pd.DataFrame, today: date) -> list[dict]:
    """Data quality checks run before anything is flagged. A stale feed is reported, never
    mistaken for a quiet market."""
    res = []

    def add(cid, ok, rule, detail, warn=False):
        res.append({"id": cid, "status": "PASS" if ok else ("WARN" if warn else "FAIL"), "rule": rule, "detail": detail})

    last = pd.to_datetime(rates["date"]).max().date()
    lag = business_days_between(last, today)
    add("F01", lag <= STALE_BUSINESS_DAYS, f"Latest rate is at most {STALE_BUSINESS_DAYS} business days old",
        f"latest {last}, {lag} business days before {today}", warn=True)
    dup = rates.duplicated(["date", "currency"]).sum()
    add("F02", dup == 0, "One rate per currency per day", f"{dup} duplicates")
    bad = (rates["inr_per_unit"] <= 0).sum()
    add("F03", bad == 0, "Every rate is positive", f"{bad} non-positive")
    counts = rates.groupby("date")["currency"].nunique()
    partial = (counts < len(CURRENCIES)).sum()
    add("F04", partial == 0, "Every day has all four currencies", f"{partial} days missing a currency", warn=True)
    gaps = pd.to_datetime(pd.Series(sorted(rates["date"].unique()))).diff().dt.days.max()
    add("F05", (gaps or 0) <= 6, "No gap longer than 6 calendar days", f"longest gap {int(gaps or 0)} days", warn=True)
    return res


def summary(scored: pd.DataFrame, dq: list[dict], today: date) -> tuple[str, bool]:
    """Markdown summary and whether the latest day needs an alert."""
    last = scored["date"].max()
    day = scored[scored["date"] == last].set_index("currency")
    lines = [f"# Rupee watch, FBIL reference rates for {last}", ""]
    stale = next(c for c in dq if c["id"] == "F01")
    if stale["status"] != "PASS":
        lines += [f"**Data is stale:** {stale['detail']}. Moves below are for {last}, not today.", ""]
    flagged = day[day["level"] != "normal"]
    alert = bool((day["level"] == "alert").any())
    if flagged.empty:
        lines.append("No unusual moves. Every currency moved within its normal range for the last three months.")
    for cur, row in flagged.iterrows():
        direction = "weakened" if row["move_pct"] > 0 else "strengthened"
        lines.append(f"- **{row['level'].upper()}: rupee {direction} {abs(row['move_pct']):.2f}% against {cur}** "
                     f"to ₹{row['inr_per_unit']:.4f}. That is {abs(row['z']):.1f} times the usual daily move.")
    lines += ["", "| Currency | ₹ per unit | Daily move | z | Level | Note |", "|---|---|---|---|---|---|"]
    for cur, row in day.iterrows():
        z = "" if pd.isna(row["z"]) else f"{row['z']:.1f}"
        lines.append(f"| {cur} | {row['inr_per_unit']:.4f} | {row['move_pct']:+.2f}% | {z} | {row['level']} | {row['record'] or ''} |")
    failed = [c for c in dq if c["status"] != "PASS"]
    lines += ["", "Data checks: " + ("all passed." if not failed else "; ".join(f"{c['id']} {c['status']}: {c['detail']}" for c in failed))]
    lines += ["", f"Method: robust z-score of the daily log move against the previous {WINDOW} moves "
              f"(watch at {Z_WATCH:.0f} and a move of at least {MIN_MOVE_WATCH}%, alert at {Z_ALERT:.0f} and {MIN_MOVE_ALERT}%). "
              "JPY is per 1 yen."]
    return "\n".join(lines) + "\n", alert


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--offline", action="store_true")
    args = ap.parse_args(argv)
    today = date.today()
    rates = pd.read_csv(RATES) if RATES.exists() else pd.DataFrame(columns=["date", "currency", "inr_per_unit"])
    if not args.offline:
        start = (pd.to_datetime(rates["date"]).max() - timedelta(days=10)).date().isoformat() if len(rates) else "2024-01-01"
        rates = merge(rates, fetch(start))
    dq = checks(rates, today)
    if any(c["status"] == "FAIL" for c in dq):
        print("\n".join(f"{c['id']} {c['status']}: {c['detail']}" for c in dq), file=sys.stderr)
        sys.exit(2)
    scored = detect(rates)
    text, alert = summary(scored, dq, today)
    FX_DIR.mkdir(parents=True, exist_ok=True)
    rates.to_csv(RATES, index=False)
    flagged = scored[scored["level"] != "normal"][["date", "currency", "inr_per_unit", "move_pct", "z", "level"]]
    flagged.round(4).to_csv(ANOMALIES, index=False)
    SUMMARY.write_text(text)
    print(text)
    if os.environ.get("GITHUB_OUTPUT"):
        with open(os.environ["GITHUB_OUTPUT"], "a") as f:
            f.write(f"alert={'true' if alert else 'false'}\nrate_date={scored['date'].max()}\n")


if __name__ == "__main__":
    main()
