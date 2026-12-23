"""Morning order check: what is overdue, what must ship today, and was yesterday normal?

The dataset ends in January 2018, so the check replays history: each real day moves the
replay date forward one day. Run: python src/daily_check.py [--as-of YYYY-MM-DD]
"""
import argparse
import os
from datetime import date, timedelta
from pathlib import Path

import duckdb
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
ORDERS = ROOT / "data" / "fact_orders.csv"
OUT = ROOT / "reports" / "daily"
REPLAY_START, REPLAY_END = date(2015, 2, 1), date(2017, 9, 30)
LAUNCH = date(2026, 12, 23)
ALERT_SIGMAS = 3


def replay_date(today: date) -> date:
    span = (REPLAY_END - REPLAY_START).days + 1
    return REPLAY_START + timedelta(days=(today - LAUNCH).days % span)


def load_orders(path: Path = ORDERS) -> pd.DataFrame:
    frame = duckdb.sql(f"SELECT * FROM read_csv('{path.as_posix()}', header = true) "
                       "WHERE is_cancelled = 0").df()
    for column in ("order_date", "ship_date", "promised_date"):
        frame[column] = pd.to_datetime(frame[column])
    return frame


def exceptions(orders: pd.DataFrame, as_of: date) -> pd.DataFrame:
    """Orders still open on the morning of as_of that are overdue or due that day."""
    day = pd.Timestamp(as_of)
    open_now = orders[(orders.order_date < day) & (orders.ship_date >= day)]
    due = open_now[open_now.promised_date <= day].copy()
    due["days_overdue"] = (day - due.promised_date).dt.days
    due["action"] = due.days_overdue.map(
        lambda n: "Ship first today" if n == 0 else "Chase and tell the customer a new date")
    columns = ["order_id", "ship_mode", "market", "region", "order_date", "promised_date",
               "days_overdue", "net_sales", "action"]
    return due[columns].sort_values(["days_overdue", "net_sales"], ascending=False)


def yesterday_vs_normal(orders: pd.DataFrame, as_of: date) -> dict:
    """On-time rate of orders shipped yesterday against the 28 days before it."""
    day = pd.Timestamp(as_of)
    recent = orders[(orders.ship_date >= day - pd.Timedelta(days=29)) & (orders.ship_date < day)]
    daily = 1 - recent.groupby("ship_date").is_late.mean()
    yesterday = day - pd.Timedelta(days=1)
    history = daily[daily.index < yesterday]
    rate = daily.get(yesterday)
    floor = history.mean() - ALERT_SIGMAS * history.std()
    return {"rate": rate, "normal": history.mean(), "floor": floor,
            "alert": rate is not None and rate < floor}


def summary(due: pd.DataFrame, stats: dict, as_of: date) -> str:
    overdue, today = due[due.days_overdue > 0], due[due.days_overdue == 0]
    lines = [f"# Order check for {as_of:%d %b %Y} (replayed history)", ""]
    if stats["rate"] is None:
        lines.append("No orders were shipped yesterday.")
    else:
        verdict = "**ALERT: below the normal range**" if stats["alert"] else "within the normal range"
        lines.append(f"Yesterday's on-time rate was {stats['rate']:.1%}, {verdict} "
                     f"(28-day average {stats['normal']:.1%}, alert below {stats['floor']:.1%}).")
    lines += ["",
              f"- Overdue and still open: {len(overdue)} orders, {overdue.net_sales.sum():,.0f} in sales",
              f"- Due today: {len(today)} orders, {today.net_sales.sum():,.0f} in sales"]
    if not overdue.empty:
        lines += ["", "| Ship mode | Overdue orders | Sales |", "|---|---|---|"]
        by_mode = overdue.groupby("ship_mode").net_sales.agg(["size", "sum"]).sort_values("size", ascending=False)
        lines += [f"| {mode} | {int(row['size'])} | {row['sum']:,.0f} |" for mode, row in by_mode.iterrows()]
    return "\n".join(lines) + "\n"


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--as-of", type=date.fromisoformat, default=replay_date(date.today()))
    as_of = parser.parse_args().as_of
    orders = load_orders()
    due = exceptions(orders, as_of)
    text = summary(due, yesterday_vs_normal(orders, as_of), as_of)
    OUT.mkdir(parents=True, exist_ok=True)
    due.to_csv(OUT / "exceptions.csv", index=False, date_format="%Y-%m-%d")
    (OUT / "summary.md").write_text(text, encoding="utf-8")
    if step_summary := os.environ.get("GITHUB_STEP_SUMMARY"):
        with open(step_summary, "a", encoding="utf-8") as handle:
            handle.write(text)
    print(text)


if __name__ == "__main__":
    main()
