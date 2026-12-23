"""Build the model and marts from raw/ into data/. Run: python src/build.py"""
import sys
from pathlib import Path

import duckdb

ROOT = Path(__file__).resolve().parents[1]
RAW = ROOT / "raw" / "orders_utf8.csv"
TABLES = ["dim_product", "fact_orders", "fact_order_lines", "mart_monthly", "mart_ship_mode",
          "mart_region", "mart_category", "mart_promise", "mart_same_day_cutoff", "dq_checks"]


def connect(raw: Path = RAW) -> duckdb.DuckDBPyConnection:
    con = duckdb.connect()
    for script in sorted((ROOT / "sql").glob("*.sql")):
        con.execute(script.read_text(encoding="utf-8").replace("${raw}", raw.as_posix()))
    return con


def main() -> None:
    if not RAW.exists():
        sys.exit("raw data missing: run python src/download.py first")
    con = connect()
    out = ROOT / "data"
    out.mkdir(exist_ok=True)
    for table in TABLES:
        con.execute(f"COPY {table} TO '{(out / f'{table}.csv').as_posix()}' (HEADER)")
    checks = con.execute("SELECT * FROM dq_checks ORDER BY id").fetchall()
    for check_id, severity, rule, failing in checks:
        state = "PASS" if failing == 0 else severity
        print(f"{check_id} {state:4} {failing:>7}  {rule}")
    if any(sev == "FAIL" and failing for _, sev, _, failing in checks):
        sys.exit("data checks failed")


if __name__ == "__main__":
    main()
