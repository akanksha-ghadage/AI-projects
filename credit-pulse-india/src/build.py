"""Build the Credit Pulse India DuckDB database from the raw RBI extracts.

Raw files are never edited by hand. This script parses them, writes clean tables,
and runs the data quality checks in src/dq.py. Run it with:

    python -m src.build            # writes data/credit_pulse.duckdb
"""

from __future__ import annotations

import csv
from datetime import date
from pathlib import Path

import duckdb

ROOT = Path(__file__).resolve().parents[1]
RAW = ROOT / "data" / "raw"
SEEDS = ROOT / "seeds"
DEFAULT_DB = ROOT / "data" / "credit_pulse.duckdb"

# The HDFC-HDFC Bank merger took effect on this date. Any year-on-year pair whose
# year-ago date is before it compares a pre-merger base with a post-merger level.
HDFC_MERGER_DATE = date(2023, 7, 1)
BANK_LEVEL_CODES = {"I", "II", "III"}


def parse_release_pairs(path: Path) -> list[dict]:
    """Parse release_pairs.txt into one row per (data month, sector)."""
    rows = []
    for line in path.read_text(encoding="utf-8").splitlines():
        if not line.strip() or line.startswith("#"):
            continue
        parts = line.split()
        data_month = parts[0]
        headers = [p for p in parts[1:] if ">" in p]
        values = [p for p in parts[1:] if "=" in p]
        bank_hdr = headers[0]
        sector_hdr = headers[1] if len(headers) > 1 else headers[0]
        for item in values:
            code, pair = item.split("=", 1)
            year_ago, current = (int(x) for x in pair.split("/"))
            hdr = bank_hdr if code in BANK_LEVEL_CODES else sector_hdr
            ya_date, cur_date = (date.fromisoformat(x) for x in hdr.split(">"))
            rows.append(
                {
                    "data_month": date.fromisoformat(data_month + "-01"),
                    "as_of_date": cur_date,
                    "year_ago_date": ya_date,
                    "sector_code": code,
                    "outstanding_cr": current,
                    "year_ago_outstanding_cr": year_ago,
                    "source_release": data_month,
                }
            )
    return rows


def build(db_path: Path = DEFAULT_DB) -> Path:
    db_path = Path(db_path)
    db_path.parent.mkdir(parents=True, exist_ok=True)
    if db_path.exists():
        db_path.unlink()
    rows = parse_release_pairs(RAW / "rbi_sibc" / "release_pairs.txt")
    con = duckdb.connect(str(db_path))
    try:
        con.execute(
            f"""
            CREATE TABLE dim_sector AS
            SELECT sector_code, sector_name, CAST(level AS INTEGER) AS level,
                   NULLIF(parent_code, '') AS parent_code, segment
            FROM read_csv('{SEEDS / 'sector_map.csv'}', header=true, all_varchar=true)
            """
        )
        con.execute(
            """
            CREATE TABLE stg_credit (
                data_month DATE, as_of_date DATE, year_ago_date DATE, sector_code VARCHAR,
                outstanding_cr BIGINT, year_ago_outstanding_cr BIGINT, source_release VARCHAR)
            """
        )
        con.executemany(
            "INSERT INTO stg_credit VALUES (?, ?, ?, ?, ?, ?, ?)",
            [tuple(r.values()) for r in rows],
        )
        con.execute(
            f"""
            CREATE TABLE fact_credit_monthly AS
            SELECT s.data_month,
                   s.as_of_date,
                   s.year_ago_date,
                   s.sector_code,
                   d.sector_name,
                   d.segment,
                   d.level,
                   d.parent_code,
                   s.outstanding_cr,
                   s.year_ago_outstanding_cr,
                   ROUND(100.0 * (s.outstanding_cr - s.year_ago_outstanding_cr)
                         / NULLIF(s.year_ago_outstanding_cr, 0), 2) AS yoy_growth_pct,
                   s.outstanding_cr - s.year_ago_outstanding_cr AS yoy_change_cr,
                   s.year_ago_date < DATE '{HDFC_MERGER_DATE.isoformat()}' AS hdfc_merger_in_growth,
                   s.source_release
            FROM stg_credit s
            JOIN dim_sector d USING (sector_code)
            """
        )
        con.execute("DROP TABLE stg_credit")
        con.execute(
            f"""
            CREATE TABLE fact_npa_bank_group AS
            SELECT bank_group,
                   year AS fiscal_year,
                   CAST(substr(year, 1, 4) AS INTEGER) + 1 AS year_end_march,
                   gross_advances_cr, net_advances_cr, gross_npa_cr,
                   gross_npa_pct_gross_adv AS gnpa_ratio_pct,
                   gross_npa_pct_assets AS gnpa_pct_assets,
                   net_npa_cr,
                   net_npa_pct_net_adv AS nnpa_ratio_pct,
                   net_npa_pct_assets AS nnpa_pct_assets
            FROM read_csv('{RAW / 'rbi_npa' / 'hbs_table50_bank_group_npa.csv'}', header=true)
            """
        )
        con.execute(
            f"""
            CREATE TABLE fact_npa_sector_mix AS
            SELECT * FROM read_csv('{RAW / 'rbi_npa' / 'tpb_table_iv20_sector_gnpa.csv'}', header=true)
            """
        )
        load_fsr(con)
        con.execute(
            """
            CREATE VIEW v_credit_latest AS
            SELECT * FROM fact_credit_monthly
            WHERE data_month = (SELECT MAX(data_month) FROM fact_credit_monthly)
            """
        )
        con.execute(
            """
            CREATE VIEW v_segment_share AS
            SELECT f.data_month, f.sector_code, f.sector_name, f.outstanding_cr,
                   ROUND(100.0 * f.outstanding_cr / SUM(f.outstanding_cr) OVER (PARTITION BY f.data_month), 2)
                       AS share_of_sector_credit_pct
            FROM fact_credit_monthly f
            WHERE f.level = 1 AND f.parent_code = 'III' AND f.sector_code <> 'II'
            """
        )
        metric_rows = [(m["name"], m["definition"], m["formula"]) for m in METRICS]
        con.execute("CREATE TABLE metric_definitions (metric VARCHAR, definition VARCHAR, formula VARCHAR)")
        con.executemany("INSERT INTO metric_definitions VALUES (?, ?, ?)", metric_rows)

        from src.dq import run_checks

        results = run_checks(con)
        con.execute(
            "CREATE TABLE dq_results (check_id VARCHAR, description VARCHAR, status VARCHAR, detail VARCHAR)"
        )
        con.executemany("INSERT INTO dq_results VALUES (?, ?, ?, ?)", results)
    finally:
        con.close()
    return db_path


BREAKDOWN = {"sector": "Broad sector", "personal": "Personal loan type", "industry": "Industry sub-sector"}
REPORT_ORDER = {"FSR December 2025": 1, "FSR June 2026": 2}


def half_year_end(label: str) -> date:
    mon, yy = label.split("-")
    return date(2000 + int(yy), 3, 31) if mon == "Mar" else date(2000 + int(yy), 9, 30)


def choose_fsr(rows: list[dict]) -> list[dict]:
    """One value per line and half-year from overlapping FSR reports. The newest report wins,
    since RBI revises; a value printed in an older report replaces the newest report's bar
    reading when the two agree within 0.15 pp (the printed one is exact)."""
    by_key: dict[tuple, list[dict]] = {}
    for r in rows:
        if r["panel"] == "sector_share":
            continue
        by_key.setdefault((r["panel"], r["category"], r["bank_group"], r["period"]), []).append(r)
    out = []
    for (panel, cat, grp, per), rs in by_key.items():
        rs.sort(key=lambda r: REPORT_ORDER[r["report"]], reverse=True)
        pick = rs[0]
        printed = [r for r in rs if r["source"] == "label"]
        if pick["source"] != "label" and printed and abs(float(printed[0]["gnpa_ratio_pct"]) - float(pick["gnpa_ratio_pct"])) <= 0.15:
            pick = printed[0]
        share = next((float(r["gnpa_ratio_pct"]) for r in rows if r["panel"] == "sector_share"
                      and r["category"] == cat and r["period"] == per and panel == "sector"), None)
        out.append((half_year_end(per), per, BREAKDOWN[panel], cat, grp, float(pick["gnpa_ratio_pct"]),
                    "printed" if pick["source"] == "label" else "read from chart bar", pick["report"], share))
    return sorted(out)


def load_fsr(con) -> None:
    with open(RAW / "fsr" / "fsr_sector_gnpa.csv", encoding="utf-8") as fh:
        rows = list(csv.DictReader(fh))
    con.execute("""CREATE TABLE stg_fsr_readings (report VARCHAR, panel VARCHAR, category VARCHAR, bank_group VARCHAR,
                   period VARCHAR, gnpa_ratio_pct DOUBLE, source VARCHAR)""")
    con.executemany("INSERT INTO stg_fsr_readings VALUES (?, ?, ?, ?, ?, ?, ?)",
                    [tuple(r.values()) for r in rows])
    con.execute("""CREATE TABLE fact_npa_fsr (half_year_end DATE, half_year VARCHAR, breakdown VARCHAR, category VARCHAR,
                   bank_group VARCHAR, gnpa_ratio_pct DOUBLE, value_source VARCHAR, report VARCHAR,
                   share_of_gnpa_pct DOUBLE)""")
    con.executemany("INSERT INTO fact_npa_fsr VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)", choose_fsr(rows))


METRICS = [
    {
        "name": "Outstanding credit",
        "definition": "Loans that banks have given and that are not yet repaid, on the reporting date, in Rs crore.",
        "formula": "outstanding_cr as reported in RBI Statement 1",
    },
    {
        "name": "Year-on-year growth",
        "definition": "Change against the same reporting date one year earlier, using both numbers from the same RBI release so a later reclassification hits both sides.",
        "formula": "100 * (outstanding_cr - year_ago_outstanding_cr) / year_ago_outstanding_cr",
    },
    {
        "name": "Share of sector credit",
        "definition": "A sector's slice of the credit that RBI splits by sector (agriculture, industry, services, personal loans) on the same date. The split covers about 95% of non-food credit.",
        "formula": "100 * sector outstanding_cr / sum of the four main sectors",
    },
    {
        "name": "Incremental credit",
        "definition": "Rupees added in the last 12 months. Shows where new lending went, which growth rates hide for small sectors.",
        "formula": "outstanding_cr - year_ago_outstanding_cr",
    },
    {
        "name": "Gross NPA ratio",
        "definition": "Loans that stopped paying for 90+ days, as a share of all gross loans, at end-March.",
        "formula": "100 * gross_npa_cr / gross_advances_cr",
    },
    {
        "name": "Net NPA ratio",
        "definition": "Bad loans left after the provisions banks have set aside, as a share of net loans.",
        "formula": "100 * net_npa_cr / net_advances_cr",
    },
]


if __name__ == "__main__":
    path = build()
    con = duckdb.connect(str(path), read_only=True)
    for row in con.execute("SELECT check_id, status, detail FROM dq_results").fetchall():
        print(" | ".join(row))
