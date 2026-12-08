"""Run the four Fabric notebooks on your own machine, with local Spark and Delta Lake.

    pip install -r lakehouse/requirements.txt     # needs Java 17 or 21
    python lakehouse/run_local.py                 # writes Delta tables under lakehouse/_local/

The notebooks are the Fabric git format (`*.Notebook/notebook-content.py`). This script runs their code cells
in order, in one Spark session, the way a Fabric pipeline would. The only change is SOURCE, which points at
this repo folder instead of GitHub. Fabric Runtime 1.3 is Spark 3.5 with Delta 3.2, the versions pinned here.
"""

from __future__ import annotations

import argparse
import os
import re
import shutil
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
PROJECT = HERE.parent
NOTEBOOKS = ["01_bronze", "02_silver", "03_gold", "04_checks"]
MARKER = re.compile(r"^# (CELL|PARAMETERS CELL|MARKDOWN|METADATA) \*+$")


def cells(notebook: str) -> list[tuple[str, str]]:
    """(kind, code) for each code cell of a Fabric notebook-content.py file."""
    out, kind, buf = [], None, []
    for line in (HERE / f"{notebook}.Notebook" / "notebook-content.py").read_text().splitlines():
        m = MARKER.match(line)
        if m:
            if kind in ("CELL", "PARAMETERS CELL"):
                out.append((kind, "\n".join(buf)))
            kind, buf = m.group(1), []
        else:
            buf.append(line)
    if kind in ("CELL", "PARAMETERS CELL"):
        out.append((kind, "\n".join(buf)))
    return out


def spark_session(warehouse: Path):
    os.environ.setdefault("PYSPARK_PYTHON", sys.executable)  # workers use the same Python as this script
    from delta import configure_spark_with_delta_pip
    from pyspark.sql import SparkSession

    builder = (SparkSession.builder.master("local[2]").appName("credit-pulse-lakehouse")
               .config("spark.sql.extensions", "io.delta.sql.DeltaSparkSessionExtension")
               .config("spark.sql.catalog.spark_catalog", "org.apache.spark.sql.delta.catalog.DeltaCatalog")
               .config("spark.sql.warehouse.dir", str(warehouse))
               .config("spark.sql.session.timeZone", "UTC")
               .config("spark.sql.shuffle.partitions", "4")
               .config("spark.ui.enabled", "false")
               .config("spark.ui.showConsoleProgress", "false"))
    spark = configure_spark_with_delta_pip(builder).getOrCreate()
    spark.sparkContext.setLogLevel("ERROR")
    return spark


def run(warehouse: Path = HERE / "_local" / "Tables", spark=None, quiet: bool = False):
    """Run all notebooks; returns the Spark session so callers can read the tables."""
    if warehouse.exists():
        shutil.rmtree(warehouse)
    warehouse.mkdir(parents=True)
    spark = spark or spark_session(warehouse)
    for nb in NOTEBOOKS:
        if not quiet:
            print(f"== {nb}")
        scope = {"spark": spark, "__name__": "__notebook__"}
        for kind, code in cells(nb):
            exec(compile(code, f"{nb}.Notebook", "exec"), scope)
            if kind == "PARAMETERS CELL":
                scope["SOURCE"] = str(PROJECT) + "/"
    return spark


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--warehouse", type=Path, default=HERE / "_local" / "Tables")
    run(ap.parse_args().warehouse)
    sys.exit(0)
