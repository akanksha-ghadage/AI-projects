"""Build a separate aggregate-only database and reserve model-request budget."""

from datetime import datetime, timezone
from pathlib import Path
import sqlite3
import time

import duckdb

from .settings import REPORTS

TABLES = ("portfolio", "segments", "monthly_portfolio", "limit_delay")
RELATIONS = {f"demo.{table}" for table in TABLES}
SCHEMA = """Use demo.portfolio for overall account count, default count, or next-month
default rate. The October outcome is already included in that row. Use demo.segments
for next-month default rates broken down by credit limit or repayment history.
Use demo.monthly_portfolio for April–September payment and delay trends. It has
no October rows and no October outcome fields. Rank months by delayed_account_months
for counts of positive delays or delay_rate for shares. positive_bill_months only counts
strictly positive bills.

demo.portfolio (one row for the full cohort; no date column)
  accounts BIGINT, defaults BIGINT, default_rate DOUBLE
demo.segments (one row per segment_type and segment)
  segment_type VARCHAR, segment VARCHAR, sort_order BIGINT,
  accounts BIGINT, defaults BIGINT, default_rate DOUBLE, lower_95 DOUBLE, upper_95 DOUBLE
  segment_type values: 'Credit limit', 'Delayed months', 'September status',
  'April–August history', 'September bill'.
  'Delayed months' labels: '0 months', '1 month', '2 months', '3+ months'.
  'September status' labels: 'No positive delay', 'Positive delay'.
  'Credit limit' labels: 'Under 50k', '50k to under 100k', '100k to under 200k', '200k and above'.
  Each segment_type describes the same accounts. When rolling up, filter to one type
  and calculate SUM(defaults) / SUM(accounts).
demo.monthly_portfolio (one row per month, April through September 2005)
  activity_month DATE, account_months BIGINT, delayed_account_months BIGINT,
  total_bill_ntd BIGINT, total_paid_ntd BIGINT, total_positive_bills_ntd BIGINT,
  positive_bill_months BIGINT, delay_rate DOUBLE
demo.limit_delay (one row per credit-limit band and delayed-month band)
  limit_band VARCHAR, delay_band VARCHAR, accounts BIGINT, defaults BIGINT, default_rate DOUBLE

Default is a single October 2005 outcome. Default rate and delay rate are decimal fractions.
All amount fields are New Taiwan dollars. Only the published aggregate columns are available.
"""


def build_aggregate_db(database):
    with duckdb.connect(str(database)) as conn:
        conn.execute("CREATE SCHEMA demo")
        for name in TABLES:
            path = REPORTS / "data" / f"{name}.csv"
            conn.execute(
                f"CREATE TABLE demo.{name} AS SELECT * FROM read_csv_auto(?, header=true)", [str(path)]
            )


def reserve_question(path: Path, cap: int, cooldown: float, *, now=None):
    """Return an error if the budget is unavailable, otherwise consume one attempt."""
    timestamp = time.time() if now is None else now
    utc_day = datetime.fromtimestamp(timestamp, tz=timezone.utc).date().isoformat()
    path.parent.mkdir(parents=True, exist_ok=True)
    with sqlite3.connect(path, timeout=3) as conn:
        conn.execute("""
            CREATE TABLE IF NOT EXISTS usage (
                utc_day TEXT PRIMARY KEY, used INTEGER NOT NULL, last_call REAL NOT NULL
            )
        """)
        conn.execute("BEGIN IMMEDIATE")
        usage = conn.execute("SELECT used, last_call FROM usage WHERE utc_day = ?", [utc_day]).fetchone()
        if cap <= 0 or (usage and usage[0] >= cap):
            return "The daily question cap has been reached. It resets at midnight UTC."
        latest = conn.execute("SELECT max(last_call) FROM usage").fetchone()[0]
        if latest is not None and timestamp - latest < cooldown:
            return f"Please wait {cooldown:g} seconds between live requests."
        conn.execute("""
            INSERT INTO usage VALUES (?, 1, ?)
            ON CONFLICT (utc_day) DO UPDATE SET used = used + 1, last_call = excluded.last_call
        """, [utc_day, timestamp])
    return None
