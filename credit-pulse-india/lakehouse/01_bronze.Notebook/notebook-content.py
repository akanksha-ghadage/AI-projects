# Fabric notebook source

# METADATA ********************

# META {
# META   "kernel_info": {
# META     "name": "synapse_pyspark"
# META   },
# META   "dependencies": {}
# META }

# MARKDOWN ********************

# # 01 Bronze: land the raw files unchanged
#
# Each source file becomes one Delta table, all columns as text, plus where it came from and when.
# Nothing is cleaned here, so any later step can be rerun from bronze.
#
# | Table | Source |
# |---|---|
# | bronze_sibc_lines | RBI sectoral credit releases, one line per release (`data/raw/rbi_sibc/release_pairs.txt`) |
# | bronze_sector_map | sector code to name map (`seeds/sector_map.csv`) |
# | bronze_npa_bank_group | RBI Handbook Table 50, NPAs by bank group |
# | bronze_fsr_readings | NPA ratios read from FSR Chart 2.3 (`scripts/extract_fsr.py`) |
# | bronze_fx_rates | FBIL reference rates, updated by the daily GitHub Action |

# PARAMETERS CELL ********************

# Where the raw files come from. In Fabric this is the repo on GitHub, so nothing needs uploading.
# The local runner (lakehouse/run_local.py) replaces it with the repo folder on disk.
SOURCE = "https://raw.githubusercontent.com/akanksha-ghadage/AI-projects/main/credit-pulse-india/"

# METADATA ********************

# META {
# META   "language": "python",
# META   "language_group": "synapse_pyspark"
# META }

# CELL ********************

import io
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd
from pyspark.sql import functions as F

INGESTED_AT = datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def read_text(rel):
    """A source file as text, from GitHub (Fabric) or from the repo folder (local run)."""
    if SOURCE.startswith("http"):
        import requests
        r = requests.get(SOURCE + rel, timeout=60)
        r.raise_for_status()
        return r.content.decode("utf-8")
    return (Path(SOURCE) / rel).read_text(encoding="utf-8")


def land_csv(rel, name):
    pdf = pd.read_csv(io.StringIO(read_text(rel)), dtype=str, keep_default_na=False)
    df = spark.createDataFrame(pdf).withColumn("_source_file", F.lit(rel)).withColumn("_ingested_at", F.lit(INGESTED_AT))
    save(df, name)

# METADATA ********************

# META {
# META   "language": "python",
# META   "language_group": "synapse_pyspark"
# META }

# CELL ********************

def save(df, name):
    """Write a Delta table to the lakehouse's Tables area, replacing the last run."""
    df.write.format("delta").mode("overwrite").option("overwriteSchema", "true").saveAsTable(name)
    print(f"{name}: {spark.table(name).count():,} rows")

# METADATA ********************

# META {
# META   "language": "python",
# META   "language_group": "synapse_pyspark"
# META }

# CELL ********************

rel = "data/raw/rbi_sibc/release_pairs.txt"
lines = [(i + 1, line) for i, line in enumerate(read_text(rel).splitlines())]
save(spark.createDataFrame(lines, "line_no INT, line STRING")
     .withColumn("_source_file", F.lit(rel)).withColumn("_ingested_at", F.lit(INGESTED_AT)), "bronze_sibc_lines")

land_csv("seeds/sector_map.csv", "bronze_sector_map")
land_csv("data/raw/rbi_npa/hbs_table50_bank_group_npa.csv", "bronze_npa_bank_group")
land_csv("data/raw/fsr/fsr_sector_gnpa.csv", "bronze_fsr_readings")
land_csv("data/fx/fbil_rates.csv", "bronze_fx_rates")

# METADATA ********************

# META {
# META   "language": "python",
# META   "language_group": "synapse_pyspark"
# META }
