"""Load the official UCI workbook and check the feature/label join grains."""

import argparse
import hashlib
import io
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path
from urllib.request import urlopen
from zipfile import ZipFile

import duckdb
import pandas as pd

from .settings import DATABASE, REPORTS, ROOT, SOURCE_URL, SOURCE_ZIP

STATUS_COLUMNS = ["PAY_0", "PAY_2", "PAY_3", "PAY_4", "PAY_5", "PAY_6"]
RAW_KEYS = {
    "accounts": ["account_id"],
    "outcomes": ["account_id"],
    "bills": ["account_id", "activity_month"],
    "payments": ["account_id", "activity_month"],
    "positive_delays": ["account_id", "activity_month"],
}


def read_source(archive_path):
    if not archive_path.exists():
        if archive_path != SOURCE_ZIP:
            raise FileNotFoundError(archive_path)
        archive_path.parent.mkdir(parents=True, exist_ok=True)
        with urlopen(SOURCE_URL, timeout=60) as response:
            source_bytes = response.read()
        with ZipFile(io.BytesIO(source_bytes)) as archive:
            if archive.testzip():
                raise ValueError("The UCI archive is corrupt.")
        archive_path.write_bytes(source_bytes)
    source_bytes = archive_path.read_bytes()
    with ZipFile(io.BytesIO(source_bytes)) as archive:
        files = [name for name in archive.namelist() if name.lower().endswith(".xls")]
        if len(files) != 1:
            raise ValueError("Expected one .xls workbook in the official UCI archive.")
        frame = pd.read_excel(io.BytesIO(archive.read(files[0])), header=1, engine="xlrd")
    return frame, hashlib.sha256(source_bytes).hexdigest()


def load_tables(conn, frame):
    months = [pd.Timestamp(2005, month, 1) for month in range(9, 3, -1)]
    columns = {
        "bills": ("bill_amount_ntd", [f"BILL_AMT{i}" for i in range(1, 7)]),
        "payments": ("payment_amount_ntd", [f"PAY_AMT{i}" for i in range(1, 7)]),
        "positive_delays": ("delay_code", STATUS_COLUMNS),
    }
    fields = ["ID", "LIMIT_BAL", "default payment next month"]
    fields += [name for _, source_fields in columns.values() for name in source_fields]
    if frame[fields].isna().any().any():
        raise ValueError("Unexpected missing field in the UCI source.")
    if (
        len(frame) != 30_000
        or frame["ID"].nunique() != len(frame)
        or set(frame["default payment next month"]) != {0, 1}
        or (frame["LIMIT_BAL"] <= 0).any()
        or (frame[[f"PAY_AMT{i}" for i in range(1, 7)]] < 0).any().any()
        or not frame[STATUS_COLUMNS].stack().between(-2, 9).all()
    ):
        raise ValueError("Unexpected UCI keys, target labels, limits, or amount/status ranges.")

    conn.execute("CREATE SCHEMA raw")
    conn.register("source_rows", frame)
    conn.execute("""
        CREATE TABLE raw.accounts AS
        SELECT ID::INTEGER AS account_id, LIMIT_BAL::BIGINT AS credit_limit_ntd
        FROM source_rows
    """)
    conn.execute("""
        CREATE TABLE raw.outcomes AS
        SELECT ID::INTEGER AS account_id, "default payment next month"::INTEGER AS default_next_month
        FROM source_rows
    """)
    for table, (measure, source_fields) in columns.items():
        month_queries = [
            f"SELECT ID::INTEGER AS account_id, DATE '{month.date()}' AS activity_month, "
            f'"{field}"::BIGINT AS {measure} FROM source_rows'
            for month, field in zip(months, source_fields, strict=True)
        ]
        monthly_sql = " UNION ALL ".join(month_queries)
        where = "WHERE delay_code > 0" if table == "positive_delays" else ""
        conn.execute(f"CREATE TABLE raw.{table} AS SELECT * FROM ({monthly_sql}) {where}")
    return {str(key): int(value) for key, value in frame[STATUS_COLUMNS].stack().value_counts().sort_index().items()}


def verify(conn, status_counts, source_hash):
    table_counts = {}
    for table, key in RAW_KEYS.items():
        keys = ", ".join(key)
        nulls = " OR ".join(f"{part} IS NULL" for part in key)
        rows, unique, missing = conn.execute(f"""
            SELECT count(*), count(DISTINCT ({keys})), count(*) FILTER (WHERE {nulls})
            FROM raw.{table}
        """).fetchone()
        if rows != unique or missing:
            raise ValueError(f"Invalid key for raw.{table}.")
        if table != "accounts":
            orphans = conn.execute(f"""
                SELECT count(*) FROM raw.{table} child
                ANTI JOIN raw.accounts parent USING (account_id)
            """).fetchone()[0]
            if orphans:
                raise ValueError(f"{orphans} orphan rows in raw.{table}.")
        table_counts[f"raw.{table}"] = rows

    count = table_counts["raw.accounts"]
    expected_delays = sum(size for code, size in status_counts.items() if int(code) > 0)
    if (
        table_counts["raw.outcomes"] != count
        or table_counts["raw.bills"] != 6 * count
        or table_counts["raw.payments"] != 6 * count
        or table_counts["raw.positive_delays"] != expected_delays
    ):
        raise ValueError("Raw table counts do not reconcile to the workbook.")

    joins = {
        "Accounts before joins": "SELECT count(*) FROM raw.accounts",
        "Accounts joined to outcomes": """
            SELECT count(*) FROM raw.accounts JOIN raw.outcomes USING (account_id)
        """,
        "Bills before joins": "SELECT count(*) FROM raw.bills",
        "Bills joined to same-month payments": """
            SELECT count(*) FROM raw.bills JOIN raw.payments USING (account_id, activity_month)
        """,
        "Bill/payment months left joined to positive delays": """
            SELECT count(*) FROM raw.bills JOIN raw.payments USING (account_id, activity_month)
            LEFT JOIN raw.positive_delays USING (account_id, activity_month)
        """,
        "Monthly activity rolled up to accounts": """
            SELECT count(DISTINCT account_id) FROM analytics.account_month_activity
        """,
        "Account rollup joined to static accounts and outcomes": """
            SELECT count(*) FROM analytics.account_features
        """,
        "Bills joined to payments on account ID alone (audit demonstration)": """
            SELECT count(*) FROM raw.bills JOIN raw.payments USING (account_id)
        """,
    }
    join_counts = {name: conn.execute(sql).fetchone()[0] for name, sql in joins.items()}
    expected = [count, count, 6 * count, 6 * count, 6 * count, count, count, 36 * count]
    if list(join_counts.values()) != expected:
        raise ValueError("Join counts do not match their intended grains.")
    for table in ["account_month_activity", "account_features", "monthly_portfolio"]:
        table_counts[f"analytics.{table}"] = conn.execute(
            f"SELECT count(*) FROM analytics.{table}"
        ).fetchone()[0]
    if table_counts["analytics.monthly_portfolio"] != 6:
        raise ValueError("The monthly portfolio should have six rows.")
    return {
        "source_zip_sha256": source_hash,
        "table_rows": table_counts,
        "join_rows": join_counts,
        "workbook_status_codes": status_counts,
    }


def build(source=SOURCE_ZIP, database=DATABASE, reports=REPORTS):
    frame, source_hash = read_source(source)
    database.parent.mkdir(parents=True, exist_ok=True)
    reports.mkdir(parents=True, exist_ok=True)
    dbt = Path(sys.executable).with_name("dbt")
    if sys.platform == "win32":
        dbt = dbt.with_suffix(".exe")
    with tempfile.TemporaryDirectory(dir=database.parent) as temp_dir:
        staged = Path(temp_dir) / database.name
        with duckdb.connect(str(staged)) as conn:
            status_counts = load_tables(conn, frame)
        subprocess.run(
            [str(dbt), "build", "--project-dir", str(ROOT / "dbt"),
             "--profiles-dir", str(ROOT / "dbt"), "--no-use-colors"],
            env={**os.environ, "CREDIT_DB_PATH": str(staged), "DBT_SEND_ANONYMOUS_USAGE_STATS": "false"},
            check=True,
        )
        with duckdb.connect(str(staged), read_only=True) as conn:
            checks = verify(conn, status_counts, source_hash)
        staged.replace(database)
    (reports / "grain_checks.json").write_text(json.dumps(checks, indent=2) + "\n")
    for join, rows in checks["join_rows"].items():
        print(f"{rows:>10,}  {join}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archive", type=Path, default=SOURCE_ZIP)
    parser.add_argument("--db", type=Path, default=DATABASE)
    args = parser.parse_args()
    build(args.archive.resolve(), args.db.resolve())
