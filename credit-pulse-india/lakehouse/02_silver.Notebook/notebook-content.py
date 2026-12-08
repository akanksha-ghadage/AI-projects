# Fabric notebook source

# METADATA ********************

# META {
# META   "kernel_info": {
# META     "name": "synapse_pyspark"
# META   },
# META   "dependencies": {}
# META }

# MARKDOWN ********************

# # 02 Silver: parse, type and pick one value per key
#
# - **silver_credit**: each release line is split into one row per sector, with the year-ago and current amounts
#   from the same release, so growth is like for like.
# - **silver_npa_bank_group**: typed NPA amounts and ratios, with the March year end as a number.
# - **silver_fsr**: one NPA ratio per line and half-year. Two FSR reports overlap; the newest wins (RBI revises),
#   but a value printed in the older report replaces a bar reading from the newer one when they agree within 0.15 pp.
# - **silver_fx_rates**: typed rates, one per currency and day.

# CELL ********************

from pyspark.sql import Window
from pyspark.sql import functions as F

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

BANK_LEVEL = ["I", "II", "III"]

lines = (spark.table("bronze_sibc_lines")
         .where(~F.col("line").startswith("#") & (F.trim("line") != ""))
         .withColumn("tok", F.split(F.trim("line"), r"\s+")))
parsed = (lines
          .withColumn("data_month", F.to_date(F.concat(F.col("tok")[0], F.lit("-01"))))
          .withColumn("headers", F.expr("filter(slice(tok, 2, size(tok)), x -> x LIKE '%>%')"))
          .withColumn("item", F.explode(F.expr("filter(slice(tok, 2, size(tok)), x -> x LIKE '%=%')")))
          .withColumn("sector_code", F.split("item", "=")[0])
          .withColumn("pair", F.split(F.split("item", "=")[1], "/"))
          .withColumn("hdr", F.when(F.col("sector_code").isin(BANK_LEVEL), F.col("headers")[0])
                             .otherwise(F.coalesce(F.col("headers")[1], F.col("headers")[0])))
          .select("data_month",
                  F.to_date(F.split("hdr", ">")[1]).alias("as_of_date"),
                  F.to_date(F.split("hdr", ">")[0]).alias("year_ago_date"),
                  "sector_code",
                  F.col("pair")[1].cast("bigint").alias("outstanding_cr"),
                  F.col("pair")[0].cast("bigint").alias("year_ago_outstanding_cr"),
                  F.date_format("data_month", "yyyy-MM").alias("source_release")))
save(parsed, "silver_credit")

save(spark.table("bronze_sector_map").select(
    "sector_code", "sector_name", F.col("level").cast("int").alias("level"),
    F.when(F.col("parent_code") != "", F.col("parent_code")).alias("parent_code"), "segment"), "silver_sector")

# METADATA ********************

# META {
# META   "language": "python",
# META   "language_group": "synapse_pyspark"
# META }

# CELL ********************

npa = spark.table("bronze_npa_bank_group")
save(npa.select(
    "bank_group",
    F.col("year").alias("fiscal_year"),
    (F.substring("year", 1, 4).cast("int") + 1).alias("year_end_march"),
    *[F.col(c).cast("bigint").alias(c) for c in ["gross_advances_cr", "net_advances_cr", "gross_npa_cr"]],
    F.col("gross_npa_pct_gross_adv").cast("double").alias("gnpa_ratio_pct"),
    F.col("gross_npa_pct_assets").cast("double").alias("gnpa_pct_assets"),
    F.col("net_npa_cr").cast("bigint").alias("net_npa_cr"),
    F.col("net_npa_pct_net_adv").cast("double").alias("nnpa_ratio_pct"),
    F.col("net_npa_pct_assets").cast("double").alias("nnpa_pct_assets")), "silver_npa_bank_group")

# METADATA ********************

# META {
# META   "language": "python",
# META   "language_group": "synapse_pyspark"
# META }

# CELL ********************

REPORT_ORDER = {"FSR December 2025": 1, "FSR June 2026": 2}
BREAKDOWN = {"sector": "Broad sector", "personal": "Personal loan type", "industry": "Industry sub-sector"}
order = F.create_map(*[F.lit(x) for kv in REPORT_ORDER.items() for x in kv])
breakdown = F.create_map(*[F.lit(x) for kv in BREAKDOWN.items() for x in kv])

r = (spark.table("bronze_fsr_readings")
     .withColumn("gnpa_ratio_pct", F.col("gnpa_ratio_pct").cast("double"))
     .withColumn("report_order", order[F.col("report")]))
key = ["panel", "category", "bank_group", "period"]
newest_first = Window.partitionBy(*key).orderBy(F.desc("report_order"))
readings = r.where(F.col("panel") != "sector_share")
newest = readings.withColumn("n", F.row_number().over(newest_first)).where("n = 1").drop("n")
printed = (readings.where(F.col("source") == "label")
           .withColumn("n", F.row_number().over(newest_first)).where("n = 1")
           .select(*key, F.col("gnpa_ratio_pct").alias("p_value"), F.col("report").alias("p_report")))
use_printed = (F.col("source") != "label") & F.col("p_value").isNotNull() & (F.abs(F.col("p_value") - F.col("gnpa_ratio_pct")) <= 0.15)
chosen = (newest.join(printed, key, "left")
          .withColumn("value_source", F.when(use_printed | (F.col("source") == "label"), "printed").otherwise("read from chart bar"))
          .withColumn("gnpa_ratio_pct", F.when(use_printed, F.col("p_value")).otherwise(F.col("gnpa_ratio_pct")))
          .withColumn("report", F.when(use_printed, F.col("p_report")).otherwise(F.col("report"))))
share = (r.where(F.col("panel") == "sector_share")
         .withColumn("n", F.row_number().over(Window.partitionBy("category", "period").orderBy(F.desc("report_order"))))
         .where("n = 1").select("category", "period", F.lit("sector").alias("panel"), F.col("gnpa_ratio_pct").alias("share_of_gnpa_pct")))
half_end = F.when(F.substring("period", 1, 3) == "Mar",
                  F.make_date(2000 + F.substring("period", 5, 2).cast("int"), F.lit(3), F.lit(31))) \
            .otherwise(F.make_date(2000 + F.substring("period", 5, 2).cast("int"), F.lit(9), F.lit(30)))
save(chosen.join(share, ["panel", "category", "period"], "left").select(
    half_end.alias("half_year_end"), F.col("period").alias("half_year"), breakdown[F.col("panel")].alias("breakdown"),
    "category", "bank_group", "gnpa_ratio_pct", "value_source", "report", "share_of_gnpa_pct"), "silver_fsr")

# METADATA ********************

# META {
# META   "language": "python",
# META   "language_group": "synapse_pyspark"
# META }

# CELL ********************

fx = (spark.table("bronze_fx_rates")
      .select(F.to_date("date").alias("date"), "currency", F.col("inr_per_unit").cast("double").alias("inr_per_unit"))
      .dropDuplicates(["date", "currency"]))
save(fx, "silver_fx_rates")

# METADATA ********************

# META {
# META   "language": "python",
# META   "language_group": "synapse_pyspark"
# META }
