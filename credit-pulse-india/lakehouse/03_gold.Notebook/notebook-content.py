# Fabric notebook source

# METADATA ********************

# META {
# META   "kernel_info": {
# META     "name": "synapse_pyspark"
# META   },
# META   "dependencies": {}
# META }

# MARKDOWN ********************

# # 03 Gold: the star schema the report and the AI analyst read
#
# - **gold_dim_sector**, **gold_dim_bank_group**
# - **gold_fact_credit_monthly**: credit by month and sector, with like-for-like growth and a flag for months whose
#   year-ago figure predates the HDFC merger (July 2023)
# - **gold_fact_npa_bank_group**, **gold_fact_npa_fsr**
# - **gold_fx_daily**: each currency and day with its % move and a robust z-score against the previous 60 moves
#   (median and MAD), flagged watch (z of 3 and a move of 0.3%) or alert (z of 4 and 0.5%). Same rule as `src/fx.py`.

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

sector = spark.table("silver_sector")
save(sector, "gold_dim_sector")
save(spark.createDataFrame([("Scheduled Commercial Banks", "All SCBs", 0), ("Public Sector Banks", "PSBs", 1),
                            ("Private Sector Banks", "PVBs", 2), ("Foreign Banks", "FBs", 3), ("Small Finance Banks", "SFBs", 4)],
                           "bank_group STRING, short_name STRING, sort_order INT"), "gold_dim_bank_group")

c = spark.table("silver_credit").join(sector, "sector_code")
save(c.select(
    "data_month", "as_of_date", "year_ago_date", "sector_code", "sector_name", "segment", "level", "parent_code",
    "outstanding_cr", "year_ago_outstanding_cr",
    F.round(100.0 * (F.col("outstanding_cr") - F.col("year_ago_outstanding_cr")) / F.when(F.col("year_ago_outstanding_cr") != 0, F.col("year_ago_outstanding_cr")), 2).alias("yoy_growth_pct"),
    (F.col("outstanding_cr") - F.col("year_ago_outstanding_cr")).alias("yoy_change_cr"),
    (F.col("year_ago_date") < F.lit("2023-07-01").cast("date")).alias("hdfc_merger_in_growth"),
    "source_release"), "gold_fact_credit_monthly")

save(spark.table("silver_npa_bank_group"), "gold_fact_npa_bank_group")
save(spark.table("silver_fsr"), "gold_fact_npa_fsr")

# METADATA ********************

# META {
# META   "language": "python",
# META   "language_group": "synapse_pyspark"
# META }

# CELL ********************

WINDOW, Z_WATCH, Z_ALERT, MIN_WATCH, MIN_ALERT = 60, 3.0, 4.0, 0.3, 0.5


def median(arr):
    """Median of an array column (mean of the middle two when the count is even); null when under 30 values."""
    s, n = F.array_sort(arr), F.size(arr)
    mid = F.when(n % 2 == 1, F.element_at(s, ((n + 1) / 2).cast("int"))) \
           .otherwise((F.element_at(s, (n / 2).cast("int")) + F.element_at(s, (n / 2 + 1).cast("int"))) / 2)
    return F.when(n >= WINDOW // 2, mid)


by_cur = Window.partitionBy("currency").orderBy("date")
fx = (spark.table("silver_fx_rates")
      .withColumn("move_pct", (F.col("inr_per_unit") / F.lag("inr_per_unit").over(by_cur) - 1) * 100)
      .withColumn("r", F.log("inr_per_unit") - F.lag(F.log("inr_per_unit")).over(by_cur))
      .withColumn("med", median(F.collect_list("r").over(by_cur.rowsBetween(-WINDOW, -1))))
      .withColumn("dev", F.abs(F.lag("r").over(by_cur) - F.col("med")))
      .withColumn("mad", median(F.collect_list("dev").over(by_cur.rowsBetween(-(WINDOW - 1), 0))))
      .withColumn("z", (F.col("r") - F.col("med")) / F.when(F.col("mad") > 0, 1.4826 * F.col("mad"))))
size, z = F.abs("move_pct"), F.abs("z")
fx = fx.withColumn("level", F.when((z >= Z_ALERT) & (size >= MIN_ALERT), "alert")
                             .when((z >= Z_WATCH) & (size >= MIN_WATCH), "watch").otherwise("normal"))
save(fx.select("date", "currency", "inr_per_unit", F.round("move_pct", 4).alias("move_pct"),
               F.round("z", 4).alias("z"), "level"), "gold_fx_daily")

# METADATA ********************

# META {
# META   "language": "python",
# META   "language_group": "synapse_pyspark"
# META }
