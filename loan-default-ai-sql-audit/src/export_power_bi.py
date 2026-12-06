"""Split the public aggregate report data into Power BI dimension and fact CSVs."""

import argparse
import json
from pathlib import Path

import pandas as pd

from .settings import DELAY_BANDS, LIMIT_BANDS, REPORTS, ROOT


def export(source, output):
    output.mkdir(parents=True, exist_ok=True)

    def write(name, frame):
        frame.to_csv(output / f"{name}.csv", index=False)

    def bands(name, column, labels):
        write(name, pd.DataFrame({f"{column}ID": range(1, len(labels) + 1), column: labels}))

    bands("DimCreditLimit", "LimitBand", LIMIT_BANDS)
    bands("DimDelay", "DelayBand", DELAY_BANDS)
    cohort = pd.read_csv(source / "limit_delay.csv")
    cohort["LimitBandID"] = cohort["limit_band"].map({label: i for i, label in enumerate(LIMIT_BANDS, 1)})
    cohort["DelayBandID"] = cohort["delay_band"].map({label: i for i, label in enumerate(DELAY_BANDS, 1)})
    write("FactCohort", cohort[["LimitBandID", "DelayBandID", "accounts", "defaults"]].rename(
        columns={"accounts": "Accounts", "defaults": "Defaults"}
    ).sort_values(["LimitBandID", "DelayBandID"]))

    segments = pd.read_csv(source / "segments.csv").rename(columns={
        "segment_type": "SegmentType", "segment": "Segment", "sort_order": "SegmentOrder",
        "accounts": "Accounts", "defaults": "Defaults",
    })
    segments["SegmentID"] = range(1, len(segments) + 1)
    write("DimSegment", segments[["SegmentID", "SegmentType", "Segment", "SegmentOrder"]])
    write("FactSegment", segments[["SegmentID", "Accounts", "Defaults"]])

    monthly = pd.read_csv(source / "monthly_portfolio.csv", parse_dates=["activity_month"])
    monthly["MonthID"] = monthly["activity_month"].dt.strftime("%Y%m").astype(int)
    monthly["MonthLabel"] = monthly["activity_month"].dt.strftime("%b %Y")
    monthly = monthly.rename(columns={
        "activity_month": "ActivityMonth", "account_months": "AccountMonths",
        "delayed_account_months": "DelayedAccountMonths", "total_bill_ntd": "BillsNTD",
        "total_paid_ntd": "PaidNTD", "total_positive_bills_ntd": "PositiveBillsNTD",
        "positive_bill_months": "PositiveBillMonths",
    })
    write("DimMonth", monthly[["MonthID", "ActivityMonth", "MonthLabel"]])
    write("FactMonthly", monthly[[
        "MonthID", "AccountMonths", "DelayedAccountMonths", "BillsNTD", "PaidNTD",
        "PositiveBillsNTD", "PositiveBillMonths",
    ]])

    scores = pd.read_csv(source / "deciles.csv").rename(columns={
        "decile": "RiskDecileID", "accounts": "Accounts", "defaults": "Defaults",
        "expected_defaults": "ExpectedDefaults",
    })
    scores["RiskDecile"] = scores["RiskDecileID"].map(lambda number: f"Decile {number}")
    write("DimRiskDecile", scores[["RiskDecileID", "RiskDecile"]])
    write("FactRiskDecile", scores[["RiskDecileID", "Accounts", "Defaults", "ExpectedDefaults"]])

    model = json.loads((source / "model.json").read_text())
    write("ModelSummary", pd.DataFrame([{
        "HoldoutAccounts": model["holdout_accounts"],
        "HoldoutDefaults": model["holdout_defaults"],
        "ROC_AUC": model["roc_auc"], "AveragePrecision": model["average_precision"],
        "BrierScore": model["brier_score"],
    }]))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, default=REPORTS / "data")
    parser.add_argument("--out", type=Path, default=ROOT / "power_bi" / "data")
    args = parser.parse_args()
    export(args.source, args.out)
