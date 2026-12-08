"""The PySpark lakehouse must give the same answers as the DuckDB build.

Needs pyspark and delta-spark (lakehouse/requirements.txt) and Java; skipped otherwise.
The lakehouse GitHub Action installs them and runs this file.
"""

import math
import shutil
from pathlib import Path

import pandas as pd
import pytest

pytest.importorskip("pyspark")
pytest.importorskip("delta")
if not shutil.which("java"):
    pytest.skip("Java is not installed", allow_module_level=True)

from src.build import build
from src.fx import detect

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture(scope="module")
def lake(tmp_path_factory):
    import sys

    sys.path.insert(0, str(ROOT / "lakehouse"))
    from run_local import run

    spark = run(tmp_path_factory.mktemp("lake") / "Tables", quiet=True)
    yield lambda name: spark.table(name).toPandas()


@pytest.fixture(scope="module")
def duck(tmp_path_factory):
    import duckdb

    con = duckdb.connect(str(build(tmp_path_factory.mktemp("db") / "t.duckdb")), read_only=True)
    yield lambda sql: con.execute(sql).df()
    con.close()


def _same(a: pd.DataFrame, b: pd.DataFrame, key: list[str]):
    a = a[sorted(b.columns)].sort_values(key).reset_index(drop=True)
    b = b[sorted(b.columns)].sort_values(key).reset_index(drop=True)
    for col in b.columns:
        if pd.api.types.is_numeric_dtype(b[col]) and not pd.api.types.is_bool_dtype(b[col]):
            assert ((a[col] - b[col]).abs().fillna(0) < 1e-9).all() and (a[col].isna() == b[col].isna()).all(), col
        else:
            assert (a[col].astype(str) == b[col].astype(str)).all(), col


def test_credit_matches_duckdb(lake, duck):
    gold = lake("gold_fact_credit_monthly")
    ref = duck("SELECT * FROM fact_credit_monthly")
    assert len(gold) == len(ref) == 989
    _same(gold, ref, ["data_month", "sector_code"])


def test_npa_tables_match_duckdb(lake, duck):
    _same(lake("gold_fact_npa_bank_group"), duck("SELECT * FROM fact_npa_bank_group"), ["bank_group", "year_end_march"])
    fsr, ref = lake("gold_fact_npa_fsr"), duck("SELECT * FROM fact_npa_fsr")
    assert len(fsr) == len(ref)
    _same(fsr, ref, ["half_year", "breakdown", "category", "bank_group"])


def test_rupee_flags_match_pandas(lake):
    gold = lake("gold_fx_daily")
    rates = pd.read_csv(ROOT / "data" / "fx" / "fbil_rates.csv", parse_dates=["date"])
    ref = detect(rates)
    ref["date"] = ref["date"].dt.date
    m = gold.merge(ref, on=["date", "currency"], suffixes=("", "_pd"))
    assert len(m) == len(gold) == len(ref)
    assert (m["level"] == m["level_pd"]).all()
    both = m["z"].notna() & m["z_pd"].notna()
    assert (m["z"].isna() == m["z_pd"].isna()).all()
    assert ((m.loc[both, "z"] - m.loc[both, "z_pd"]).abs() < 1e-3).all()
    assert (gold["level"] == "alert").sum() > 0


def test_lakehouse_checks_all_pass(lake):
    dq = lake("gold_dq_results")
    assert len(dq) == 10 and not (dq["status"] == "FAIL").any()
