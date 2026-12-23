"""Checks on the committed outputs, so they run without the 96 MB download."""
import csv
import re
import sys
from datetime import date
from pathlib import Path

import duckdb
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT / "scripts")]
import build_excel  # noqa: E402
import build_powerbi  # noqa: E402
import daily_check  # noqa: E402

DATA = ROOT / "data"


def query(sql: str):
    return duckdb.sql(sql.replace("{data}", DATA.as_posix())).fetchall()


def test_no_failing_data_checks():
    assert query("SELECT id FROM '{data}/dq_checks.csv' WHERE severity = 'FAIL' AND failing > 0") == []


def test_order_and_line_totals_agree():
    orders = query("SELECT sum(net_sales), sum(line_count) FROM '{data}/fact_orders.csv'")[0]
    lines = query("SELECT sum(net_sales), count(*) FROM '{data}/fact_order_lines.csv'")[0]
    assert orders[0] == pytest.approx(lines[0], abs=1)
    assert orders[1] == lines[1]


def test_readme_late_share_matches_data():
    share = query("SELECT avg(is_late) FROM '{data}/fact_orders.csv' WHERE is_cancelled = 0 AND comparable = 1")[0][0]
    assert f"{share:.0%}" in (ROOT / "README.md").read_text(encoding="utf-8")


def test_exceptions_are_open_and_due():
    as_of = date(2017, 6, 15)
    orders = daily_check.load_orders()
    due = daily_check.exceptions(orders, as_of)
    assert not due.empty and (due.days_overdue >= 0).all()
    open_orders = orders.set_index("order_id").loc[due.order_id]
    assert (open_orders.ship_date >= "2017-06-15").all()
    assert (open_orders.order_date < "2017-06-15").all()


def test_replay_date_stays_inside_history():
    for today in (date(2026, 12, 23), date(2027, 1, 1), date(2035, 6, 30)):
        assert daily_check.REPLAY_START <= daily_check.replay_date(today) <= daily_check.REPLAY_END


def test_powerbi_columns_match_the_csv_headers():
    for table, columns in build_powerbi.TABLES.items():
        with (DATA / f"{table}.csv").open(encoding="utf-8") as handle:
            assert next(csv.reader(handle)) == [name for name, _ in columns], table


def test_power_query_returns_the_excel_columns():
    text = (ROOT / "excel" / "orders_query.pq").read_text(encoding="utf-8")
    selected = re.search(r"Table\.SelectColumns\(WithMonth, \{(.*?)\}\)", text).group(1)
    assert re.findall(r'"(\w+)"', selected) == build_excel.COLUMNS
