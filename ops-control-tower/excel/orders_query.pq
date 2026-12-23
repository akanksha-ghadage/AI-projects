// Power Query for the Orders sheet: the last three full months of comparable data.
let
    BaseUrl = "https://raw.githubusercontent.com/akanksha-ghadage/AI-projects/main/ops-control-tower/",
    Source = Csv.Document(Web.Contents(BaseUrl & "data/fact_orders.csv"), [Delimiter = ",", Encoding = 65001, QuoteStyle = QuoteStyle.Csv]),
    Promoted = Table.PromoteHeaders(Source, [PromoteAllScalars = true]),
    Typed = Table.TransformColumnTypes(Promoted, {{"order_id", Int64.Type}, {"order_date", type date}, {"promised_date", type date}, {"ship_date", type date}, {"is_cancelled", Int64.Type}, {"is_late", Int64.Type}, {"net_sales", type number}}, "en-US"),
    Window = Table.SelectRows(Typed, each [order_date] >= #date(2017, 7, 1) and [order_date] <= #date(2017, 9, 30)),
    Trimmed = Table.TransformColumns(Window, {{"region", Text.Trim, type text}}),
    WithMonth = Table.AddColumn(Trimmed, "month", each Date.StartOfMonth([order_date]), type date),
    Ordered = Table.SelectColumns(WithMonth, {"order_id", "month", "order_date", "promised_date", "ship_date", "ship_mode", "market", "region", "is_cancelled", "is_late", "net_sales"})
in
    Ordered
