# Fabric notebook source

# METADATA ********************

# META {
# META   "kernel_info": {
# META     "name": "synapse_pyspark"
# META   },
# META   "dependencies": {}
# META }

# MARKDOWN ********************

# # 04 Checks: test the gold tables before anyone reads them
#
# Each check is PASS, WARN or FAIL and is saved to **gold_dq_results**. The notebook stops with an error on any FAIL,
# so a scheduled pipeline run goes red instead of publishing bad numbers.

# CELL ********************

from pyspark.sql import functions as F

results = []


def check(cid, description, ok, detail, warn=False):
    results.append((cid, description, "PASS" if ok else ("WARN" if warn else "FAIL"), str(detail)))


credit = spark.table("gold_fact_credit_monthly")
months = credit.select("data_month").distinct().count()
lo, hi = credit.agg(F.min("data_month"), F.max("data_month")).first()
expected = (hi.year - lo.year) * 12 + hi.month - lo.month + 1
check("L01", "Every month between the first and last release is present", months == expected, f"{months} of {expected} months")

dups = credit.groupBy("data_month", "sector_code").count().where("count > 1").count()
check("L02", "One row per month and sector", dups == 0, f"{dups} duplicate keys")

per_month = credit.groupBy("data_month").count().select(F.min("count"), F.max("count")).first()
check("L03", "Every release has the same number of sector lines", per_month[0] == per_month[1], f"{per_month[0]} to {per_month[1]} lines")

bad = credit.where("outstanding_cr IS NULL OR outstanding_cr < 0 OR year_ago_outstanding_cr IS NULL").count()
check("L04", "No missing or negative amounts", bad == 0, f"{bad} bad values")

wide = credit.groupBy("data_month").pivot("sector_code", ["I", "II", "III"]).agg(F.first("outstanding_cr"))
gap = wide.select(F.max(F.abs(F.col("I") - F.col("II") - F.col("III")))).first()[0]
check("L05", "Bank credit = food credit + non-food credit", gap <= 2, f"largest gap Rs {gap} crore (rounding allows 2)")

orphans = spark.table("silver_credit").join(spark.table("gold_dim_sector"), "sector_code", "left_anti").count()
check("L06", "Every sector code is in the sector table", orphans == 0, f"{orphans} unknown codes")

npa = spark.table("gold_fact_npa_bank_group")
off = npa.where(F.abs(100 * F.col("gross_npa_cr") / F.col("gross_advances_cr") - F.col("gnpa_ratio_pct")) > 0.15).count()
check("L07", "Gross NPA ratio matches gross NPA / gross advances", off == 0, f"{off} rows off by more than 0.15 pp")

fsr = spark.table("gold_fact_npa_fsr")
fdup = fsr.groupBy("half_year", "breakdown", "category", "bank_group").count().where("count > 1").count()
frange = fsr.where("gnpa_ratio_pct < 0 OR gnpa_ratio_pct > 30").count()
check("L08", "FSR: one ratio per line and half-year, all between 0 and 30%", fdup == 0 and frange == 0, f"{fdup} duplicates, {frange} out of range")

fx = spark.table("gold_fx_daily")
fxdup = fx.groupBy("date", "currency").count().where("count > 1").count()
check("L09", "Rupee rates: one per currency and day", fxdup == 0, f"{fxdup} duplicates")
last = fx.agg(F.max("date")).first()[0]
age = (spark.range(1).select(F.current_date()).first()[0] - last).days
check("L10", "Rupee rates are recent (within 10 days)", age <= 10, f"latest {last}, {age} days old", warn=True)

save_df = spark.createDataFrame(results, "check_id STRING, description STRING, status STRING, detail STRING")
save_df.write.format("delta").mode("overwrite").option("overwriteSchema", "true").saveAsTable("gold_dq_results")
for row in results:
    print(" | ".join(row))
failed = [r[0] for r in results if r[2] == "FAIL"]
assert not failed, f"Data checks failed: {failed}"

# METADATA ********************

# META {
# META   "language": "python",
# META   "language_group": "synapse_pyspark"
# META }
