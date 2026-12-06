let
    Read = (name as text, types as list) as table =>
        let
            Separator = if Text.EndsWith(DataFolder, "\") then "" else "\",
            Bytes = File.Contents(DataFolder & Separator & name & ".csv"),
            Rows = Csv.Document(Bytes, [Delimiter = ",", Encoding = 65001, QuoteStyle = QuoteStyle.Csv]),
            Headers = Table.PromoteHeaders(Rows, [PromoteAllScalars = true])
        in
            Table.TransformColumnTypes(Headers, types, "en-US"),
    Bundle = [
        DimCreditLimit = Read("DimCreditLimit", {{"LimitBandID", Int64.Type}, {"LimitBand", type text}}),
        DimDelay = Read("DimDelay", {{"DelayBandID", Int64.Type}, {"DelayBand", type text}}),
        DimMonth = Read("DimMonth", {{"MonthID", Int64.Type}, {"ActivityMonth", type date}, {"MonthLabel", type text}}),
        DimRiskDecile = Read("DimRiskDecile", {{"RiskDecileID", Int64.Type}, {"RiskDecile", type text}}),
        DimSegment = Read("DimSegment", {{"SegmentID", Int64.Type}, {"SegmentType", type text}, {"Segment", type text}, {"SegmentOrder", Int64.Type}}),
        FactCohort = Read("FactCohort", {{"LimitBandID", Int64.Type}, {"DelayBandID", Int64.Type}, {"Accounts", Int64.Type}, {"Defaults", Int64.Type}}),
        FactSegment = Read("FactSegment", {{"SegmentID", Int64.Type}, {"Accounts", Int64.Type}, {"Defaults", Int64.Type}}),
        FactMonthly = Read("FactMonthly", {
            {"MonthID", Int64.Type}, {"AccountMonths", Int64.Type}, {"DelayedAccountMonths", Int64.Type},
            {"BillsNTD", Int64.Type}, {"PaidNTD", Int64.Type}, {"PositiveBillsNTD", Int64.Type}, {"PositiveBillMonths", Int64.Type}
        }),
        FactRiskDecile = Read("FactRiskDecile", {{"RiskDecileID", Int64.Type}, {"Accounts", Int64.Type}, {"Defaults", Int64.Type}, {"ExpectedDefaults", type number}}),
        ModelSummary = Read("ModelSummary", {{"HoldoutAccounts", Int64.Type}, {"HoldoutDefaults", Int64.Type},
            {"ROC_AUC", type number}, {"AveragePrecision", type number}, {"BrierScore", type number}})
    ]
in
    Bundle
