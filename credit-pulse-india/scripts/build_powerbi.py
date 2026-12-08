"""Write the Power BI project (PBIP: TMDL semantic model + PBIR report) and its data files.

    python -m scripts.build_powerbi

Outputs, all under powerbi/:
  data/*.csv                      star schema exported from the DuckDB build
  CreditPulse.pbip                open this in Power BI Desktop
  CreditPulse.SemanticModel/      tables, relationships and DAX measures in TMDL
  CreditPulse.Report/             three report pages in PBIR

The model loads every table from raw.githubusercontent.com (parameter BaseUrl), so a refresh picks
up what is on main, including the rupee rates the daily GitHub Action commits. The month calendar
is built in Power Query, so it never runs out.
"""

from __future__ import annotations

import json
import shutil
import uuid
from pathlib import Path

import duckdb

from src.build import DEFAULT_DB, build

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "powerbi"
NAME = "CreditPulse"
BASE_URL = "https://raw.githubusercontent.com/akanksha-ghadage/AI-projects/main/credit-pulse-india/"
THEME = Path(__file__).with_name("powerbi_base_theme_CY24SU10.json")


def tag(*parts) -> str:
    """Stable lineage tags, so regenerating the files gives a clean diff."""
    return str(uuid.uuid5(uuid.NAMESPACE_URL, "credit-pulse-india/" + "/".join(parts)))


# ---------------------------------------------------------------- data export

EXPORTS = {
    "dim_sector": "SELECT sector_code, sector_name, level, COALESCE(parent_code, '') AS parent_code, segment "
                  "FROM dim_sector ORDER BY sector_code",
    "dim_bank_group": """SELECT * FROM (VALUES ('Scheduled Commercial Banks', 'All SCBs', 0),
                           ('Public Sector Banks', 'PSBs', 1), ('Private Sector Banks', 'PVBs', 2),
                           ('Foreign Banks', 'FBs', 3), ('Small Finance Banks', 'SFBs', 4))
                         t(bank_group, short_name, sort_order)""",
    "fact_credit_monthly": "SELECT data_month AS month_start, sector_code, outstanding_cr, year_ago_outstanding_cr, "
                           "source_release FROM fact_credit_monthly ORDER BY 1, 2",
    "fact_npa_bank_group": "SELECT make_date(year_end_march, 3, 1) AS month_start, fiscal_year, year_end_march, "
                           "bank_group, gross_advances_cr, net_advances_cr, gross_npa_cr, net_npa_cr "
                           "FROM fact_npa_bank_group ORDER BY 1, 4",
    "fact_npa_fsr": "SELECT date_trunc('month', half_year_end)::DATE AS month_start, half_year, breakdown, category, "
                    "bank_group, gnpa_ratio_pct, share_of_gnpa_pct, value_source, report FROM fact_npa_fsr ORDER BY 1, 3, 4, 5",
    "dq_results": "SELECT check_id, description, status, detail FROM dq_results ORDER BY 1",
}


def export_data(db: Path) -> None:
    folder = OUT / "data"
    folder.mkdir(parents=True, exist_ok=True)
    con = duckdb.connect(str(db), read_only=True)
    try:
        for name, sql in EXPORTS.items():
            con.execute(f"COPY ({sql}) TO '{folder / (name + '.csv')}' (HEADER, DELIMITER ',')")
    finally:
        con.close()


# ---------------------------------------------------------------- semantic model

# (column, TMDL dataType, Power Query type, format string or None, hidden)
S, I, D, T = "string", "int64", "double", "dateTime"
TABLES = {
    "dim_sector": ("powerbi/data/dim_sector.csv", [
        ("sector_code", S, "type text", None, False), ("sector_name", S, "type text", None, False),
        ("level", I, "Int64.Type", "0", False), ("parent_code", S, "type text", None, True),
        ("segment", S, "type text", None, False)]),
    "dim_bank_group": ("powerbi/data/dim_bank_group.csv", [
        ("bank_group", S, "type text", None, False), ("short_name", S, "type text", None, False),
        ("sort_order", I, "Int64.Type", "0", True)]),
    "fact_credit_monthly": ("powerbi/data/fact_credit_monthly.csv", [
        ("month_start", T, "type date", "mmm yyyy", True), ("sector_code", S, "type text", None, True),
        ("outstanding_cr", I, "Int64.Type", "#,0", True), ("year_ago_outstanding_cr", I, "Int64.Type", "#,0", True),
        ("source_release", S, "type text", None, False)]),
    "fact_npa_bank_group": ("powerbi/data/fact_npa_bank_group.csv", [
        ("month_start", T, "type date", "mmm yyyy", True), ("fiscal_year", S, "type text", None, False),
        ("year_end_march", I, "Int64.Type", "0", False), ("bank_group", S, "type text", None, True),
        ("gross_advances_cr", I, "Int64.Type", "#,0", True), ("net_advances_cr", I, "Int64.Type", "#,0", True),
        ("gross_npa_cr", I, "Int64.Type", "#,0", True), ("net_npa_cr", I, "Int64.Type", "#,0", True)]),
    "fact_npa_fsr": ("powerbi/data/fact_npa_fsr.csv", [
        ("month_start", T, "type date", "mmm yyyy", False), ("half_year", S, "type text", None, False),
        ("breakdown", S, "type text", None, False), ("category", S, "type text", None, False),
        ("bank_group", S, "type text", None, False), ("gnpa_ratio_pct", D, "type number", "0.0", True),
        ("share_of_gnpa_pct", D, "type number", "0.0", True), ("value_source", S, "type text", None, False),
        ("report", S, "type text", None, False)]),
    "fact_fx_rates": ("data/fx/fbil_rates.csv", [
        ("date", T, "type date", "dd mmm yyyy", False), ("currency", S, "type text", None, False),
        ("inr_per_unit", D, "type number", "0.0000", True)]),
    "fact_fx_flags": ("data/fx/anomalies.csv", [
        ("date", T, "type date", "dd mmm yyyy", False), ("currency", S, "type text", None, False),
        ("inr_per_unit", D, "type number", "0.0000", False), ("move_pct", D, "type number", "0.00", False),
        ("z", D, "type number", "0.0", False), ("level", S, "type text", None, False)]),
    "dq_results": ("powerbi/data/dq_results.csv", [
        ("check_id", S, "type text", None, False), ("description", S, "type text", None, False),
        ("status", S, "type text", None, False), ("detail", S, "type text", None, False)]),
}
# fx tables get month_start added in Power Query
DERIVED_MONTH = {"fact_fx_rates", "fact_fx_flags"}

DIM_DATE_M = """let
    Start = #date(2013, 3, 1),
    End = Date.StartOfMonth(Date.AddMonths(Date.From(DateTime.LocalNow()), 12)),
    Months = List.Generate(() => Start, each _ <= End, each Date.AddMonths(_, 1)),
    AsTable = Table.FromList(Months, Splitter.SplitByNothing(), {"month_start"}),
    Typed = Table.TransformColumnTypes(AsTable, {{"month_start", type date}}),
    AddYear = Table.AddColumn(Typed, "year", each Date.Year([month_start]), Int64.Type),
    AddMonth = Table.AddColumn(AddYear, "month_num", each Date.Month([month_start]), Int64.Type),
    AddLabel = Table.AddColumn(AddMonth, "month_label", each Date.ToText([month_start], "MMM yyyy", "en-US"), type text),
    AddSort = Table.AddColumn(AddLabel, "month_sort", each [year] * 100 + [month_num], Int64.Type),
    AddFY = Table.AddColumn(AddSort, "fiscal_year", each
        let y = if [month_num] >= 4 then [year] else [year] - 1
        in Text.From(y) & "-" & Text.End(Text.From(y + 1), 2), type text)
in
    AddFY"""
DIM_DATE_COLS = [("month_start", T, None, "mmm yyyy", False), ("year", I, None, "0", False),
                 ("month_num", I, None, "0", True), ("month_label", S, None, None, False),
                 ("month_sort", I, None, "0", True), ("fiscal_year", S, None, None, False)]

MEASURES = [
    # name, DAX, format, folder, description
    ("Credit Outstanding (Rs lakh cr)", "DIVIDE ( SUM ( fact_credit_monthly[outstanding_cr] ), 100000 )",
     "#,0.0", "Credit", "Credit outstanding in the current filter, Rs lakh crore. Pick one level of the sector tree, or totals double count."),
    ("Credit YoY Growth %",
     "VAR cur = SUM ( fact_credit_monthly[outstanding_cr] )\nVAR ago = SUM ( fact_credit_monthly[year_ago_outstanding_cr] )\nRETURN DIVIDE ( cur - ago, ago )",
     "0.0%", "Credit", "Growth against the year-ago figure printed in the same RBI release (like for like)."),
    ("Credit Added 12m (Rs lakh cr)",
     "DIVIDE ( SUM ( fact_credit_monthly[outstanding_cr] ) - SUM ( fact_credit_monthly[year_ago_outstanding_cr] ), 100000 )",
     "#,0.00", "Credit", "Rupees of credit added over 12 months, Rs lakh crore."),
    ("Latest Credit Month",
     "CALCULATE ( MAX ( fact_credit_monthly[month_start] ), REMOVEFILTERS ( dim_date ) )",
     "mmm yyyy", "Credit", "Most recent month in the credit data."),
    ("Credit Added 12m, Latest (Rs lakh cr)",
     "VAR m = [Latest Credit Month]\nRETURN CALCULATE ( [Credit Added 12m (Rs lakh cr)], REMOVEFILTERS ( dim_date ), dim_date[month_start] = m )",
     "#,0.00", "Credit", "Credit added over 12 months to the latest month."),
    ("Bank Credit, Latest (Rs lakh cr)",
     "VAR m = [Latest Credit Month]\nRETURN CALCULATE ( [Credit Outstanding (Rs lakh cr)], REMOVEFILTERS ( dim_date ), dim_date[month_start] = m, REMOVEFILTERS ( dim_sector ), dim_sector[sector_code] = \"I\" )",
     "#,0.0", "Credit", "Total bank credit in the latest month."),
    ("Bank Credit Growth, Latest %",
     "VAR m = [Latest Credit Month]\nRETURN CALCULATE ( [Credit YoY Growth %], REMOVEFILTERS ( dim_date ), dim_date[month_start] = m, REMOVEFILTERS ( dim_sector ), dim_sector[sector_code] = \"I\" )",
     "0.0%", "Credit", "Year-on-year growth of total bank credit in the latest month."),
    ("Bank Credit Added, Latest (Rs lakh cr)",
     "VAR m = [Latest Credit Month]\nRETURN CALCULATE ( [Credit Added 12m (Rs lakh cr)], REMOVEFILTERS ( dim_date ), dim_date[month_start] = m, REMOVEFILTERS ( dim_sector ), dim_sector[sector_code] = \"I\" )",
     "#,0.0", "Credit", "Bank credit added in the 12 months to the latest month."),
    ("Gross NPA Ratio %",
     "DIVIDE ( SUM ( fact_npa_bank_group[gross_npa_cr] ), SUM ( fact_npa_bank_group[gross_advances_cr] ) )",
     "0.0%", "Bad loans", "Gross NPAs over gross advances, summed first and divided once (never an average of ratios)."),
    ("Net NPA Ratio %",
     "DIVIDE ( SUM ( fact_npa_bank_group[net_npa_cr] ), SUM ( fact_npa_bank_group[net_advances_cr] ) )",
     "0.0%", "Bad loans", "Net NPAs over net advances."),
    ("Gross NPA Ratio, Latest (all banks) %",
     "VAR y = CALCULATE ( MAX ( fact_npa_bank_group[year_end_march] ), REMOVEFILTERS ( dim_date ) )\nRETURN CALCULATE ( [Gross NPA Ratio %], REMOVEFILTERS ( dim_date ), fact_npa_bank_group[year_end_march] = y, REMOVEFILTERS ( dim_bank_group ), dim_bank_group[bank_group] = \"Scheduled Commercial Banks\" )",
     "0.0%", "Bad loans", "Gross NPA ratio of all scheduled commercial banks at the latest end-March."),
    ("Gross NPA Ratio Change (pp)",
     "VAR y = MAX ( fact_npa_bank_group[year_end_march] )\nVAR prev = CALCULATE ( [Gross NPA Ratio %], REMOVEFILTERS ( dim_date ), fact_npa_bank_group[year_end_march] = y - 1 )\nRETURN IF ( NOT ISBLANK ( prev ), ( [Gross NPA Ratio %] - prev ) * 100 )",
     "+0.0;-0.0;0.0", "Bad loans", "Change in percentage points against the year before."),
    ("FSR GNPA Ratio %",
     "IF (\n    HASONEVALUE ( fact_npa_fsr[category] ) && HASONEVALUE ( fact_npa_fsr[bank_group] ) && HASONEVALUE ( fact_npa_fsr[month_start] ),\n    MAX ( fact_npa_fsr[gnpa_ratio_pct] ) / 100\n)",
     "0.0%", "Bad loans", "Gross NPA ratio from the Financial Stability Report. Blank unless one line, one bank group and one half-year are selected: RBI's ratios can't be averaged."),
    ("FSR GNPA Ratio, Latest %",
     "VAR h = CALCULATE ( MAX ( fact_npa_fsr[month_start] ), REMOVEFILTERS ( dim_date ) )\nRETURN CALCULATE ( [FSR GNPA Ratio %], REMOVEFILTERS ( dim_date ), fact_npa_fsr[month_start] = h )",
     "0.0%", "Bad loans", "FSR gross NPA ratio at the latest half-year end."),
    ("Share of Bad Loans, Latest %",
     "VAR h = CALCULATE ( MAX ( fact_npa_fsr[month_start] ), REMOVEFILTERS ( dim_date ) )\nRETURN CALCULATE ( MAX ( fact_npa_fsr[share_of_gnpa_pct] ) / 100, REMOVEFILTERS ( dim_date ), fact_npa_fsr[month_start] = h, fact_npa_fsr[breakdown] = \"Broad sector\" )",
     "0.0%", "Bad loans", "A broad sector's share of all gross NPAs at the latest half-year end."),
    ("INR per Unit", "AVERAGE ( fact_fx_rates[inr_per_unit] )", "0.00", "Rupee",
     "FBIL reference rate, rupees per unit (per yen for JPY). Pick one currency."),
    ("INR per USD, Latest",
     "VAR d = CALCULATE ( MAX ( fact_fx_rates[date] ), REMOVEFILTERS ( dim_date ), fact_fx_rates[currency] = \"USD\" )\nRETURN CALCULATE ( AVERAGE ( fact_fx_rates[inr_per_unit] ), REMOVEFILTERS ( dim_date ), fact_fx_rates[currency] = \"USD\", fact_fx_rates[date] = d )",
     "0.00", "Rupee", "Latest FBIL rupee-dollar rate in the data."),
    ("Rupee Alerts", "CALCULATE ( COUNTROWS ( fact_fx_flags ), fact_fx_flags[level] = \"alert\" )", "0", "Rupee",
     "Days flagged as alerts (z of at least 4 and a move of at least 0.5%)."),
    ("Rupee Watches", "CALCULATE ( COUNTROWS ( fact_fx_flags ), fact_fx_flags[level] = \"watch\" )", "0", "Rupee",
     "Days flagged as watch (z of at least 3 and a move of at least 0.3%)."),
]

RELATIONSHIPS = [
    ("fact_credit_monthly", "month_start", "dim_date", "month_start"),
    ("fact_credit_monthly", "sector_code", "dim_sector", "sector_code"),
    ("fact_npa_bank_group", "month_start", "dim_date", "month_start"),
    ("fact_npa_bank_group", "bank_group", "dim_bank_group", "bank_group"),
    ("fact_npa_fsr", "month_start", "dim_date", "month_start"),
    ("fact_fx_rates", "month_start", "dim_date", "month_start"),
    ("fact_fx_flags", "month_start", "dim_date", "month_start"),
]


def _column(table, name, dtype, fmt, hidden, sort_by=None):
    lines = [f"\tcolumn {name}", f"\t\tdataType: {dtype}"]
    if fmt:
        lines.append(f"\t\tformatString: {fmt}")
    if hidden:
        lines.append("\t\tisHidden")
    lines += [f"\t\tlineageTag: {tag(table, name)}", "\t\tsummarizeBy: none", f"\t\tsourceColumn: {name}"]
    if sort_by:
        lines.append(f"\t\tsortByColumn: {sort_by}")
    lines += ["", "\t\tannotation SummarizationSetBy = Automatic"]
    if dtype == T:
        lines += ["", "\t\tannotation UnderlyingDateTimeDataType = Date"]
    return "\n".join(lines) + "\n"


def _m_block(m: str) -> str:
    return "\n".join("\t\t\t\t" + line for line in m.splitlines())


def csv_m(table: str) -> str:
    path, cols = TABLES[table]
    types = ", ".join(f'{{"{c}", {pq}}}' for c, _, pq, _, _ in cols)
    steps = [
        "let",
        f'    Source = Csv.Document(Web.Contents(BaseUrl & "{path}"), [Delimiter = ",", Encoding = 65001, QuoteStyle = QuoteStyle.Csv]),',
        "    Promoted = Table.PromoteHeaders(Source, [PromoteAllScalars = true]),",
        f'    Kept = Table.SelectColumns(Promoted, {{{", ".join(chr(34) + c + chr(34) for c, *_ in cols)}}}),',
        f'    Typed = Table.TransformColumnTypes(Kept, {{{types}}}, "en-US")',
    ]
    last = "Typed"
    if table in DERIVED_MONTH:
        steps[-1] += ","
        steps.append('    WithMonth = Table.AddColumn(Typed, "month_start", each Date.StartOfMonth([date]), type date)')
        last = "WithMonth"
    steps += ["in", f"    {last}"]
    return "\n".join(steps)


def table_tmdl(table: str) -> str:
    _, cols = TABLES[table]
    body = [f"table {table}", f"\tlineageTag: {tag(table)}", ""]
    for c, dt, _, fmt, hidden in cols:
        body.append(_column(table, c, dt, fmt, hidden))
    if table in DERIVED_MONTH:
        body.append(_column(table, "month_start", T, "mmm yyyy", True))
    body += [f"\tpartition {table} = m", "\t\tmode: import", "\t\tsource =", _m_block(csv_m(table)), "",
             "\tannotation PBI_ResultType = Table", ""]
    return "\n".join(body)


def dim_date_tmdl() -> str:
    body = ["table dim_date", f"\tlineageTag: {tag('dim_date')}", "\tdataCategory: Time", ""]
    for c, dt, _, fmt, hidden in DIM_DATE_COLS:
        sort = "month_sort" if c == "month_label" else None
        body.append(_column("dim_date", c, dt, fmt, hidden, sort))
        if c == "month_start":
            body[-1] = body[-1].replace("\t\tsummarizeBy: none", "\t\tisKey\n\t\tsummarizeBy: none")
    body += ["\tpartition dim_date = m", "\t\tmode: import", "\t\tsource =", _m_block(DIM_DATE_M), "",
             "\tannotation PBI_ResultType = Table", ""]
    return "\n".join(body)


def measures_tmdl() -> str:
    body = ["table Measures", f"\tlineageTag: {tag('Measures')}", ""]
    for name, dax, fmt, folder, desc in MEASURES:
        body.append(f"\t/// {desc}")
        body.append(f"\tmeasure '{name}' = ```")
        body += ["\t\t\t" + line for line in dax.splitlines()]
        body.append("\t\t\t```")
        body.append(f"\t\tformatString: {fmt}")
        body.append(f"\t\tdisplayFolder: {folder}")
        body.append(f"\t\tlineageTag: {tag('Measures', name)}")
        body.append("")
    body += ["\tcolumn Value", "\t\tisHidden", "\t\tformatString: 0", f"\t\tlineageTag: {tag('Measures', 'Value')}",
             "\t\tsummarizeBy: sum", "\t\tisNameInferred", "\t\tsourceColumn: [Value]", "",
             "\t\tannotation SummarizationSetBy = Automatic", "",
             "\tpartition Measures = calculated", "\t\tmode: import", "\t\tsource = ```", "\t\t\t\t{0}", "\t\t\t\t```", ""]
    return "\n".join(body)


def write_model() -> None:
    sm = OUT / f"{NAME}.SemanticModel"
    d = sm / "definition"
    (d / "tables").mkdir(parents=True, exist_ok=True)
    (sm / "definition.pbism").write_text(json.dumps({"version": "4.1", "settings": {}}, indent=2) + "\n")
    (sm / ".platform").write_text(json.dumps({
        "$schema": "https://developer.microsoft.com/json-schemas/fabric/gitIntegration/platformProperties/2.0.0/schema.json",
        "metadata": {"type": "SemanticModel", "displayName": NAME},
        "config": {"version": "2.0", "logicalId": tag("semantic-model")}}, indent=2) + "\n")
    (d / "database.tmdl").write_text("database\n\tcompatibilityLevel: 1567\n\n")
    tables = ["dim_date", *TABLES, "Measures"]
    model = ["model Model", "\tculture: en-US", "\tdefaultPowerBIDataSourceVersion: powerBI_V3",
             "\tdiscourageImplicitMeasures", "\tsourceQueryCulture: en-US", "\tdataAccessOptions",
             "\t\tlegacyRedirects", "\t\treturnErrorValuesAsNull", "",
             "annotation __PBI_TimeIntelligenceEnabled = 0", "",
             f"annotation PBI_QueryOrder = {json.dumps(['BaseUrl', *tables[:-1]])}", ""]
    model += [f"ref table {t}" for t in tables] + [""]
    (d / "model.tmdl").write_text("\n".join(model))
    (d / "expressions.tmdl").write_text(
        f'expression BaseUrl = "{BASE_URL}" meta [IsParameterQuery=true, Type="Text", IsParameterQueryRequired=true]\n'
        f"\tlineageTag: {tag('BaseUrl')}\n\n\tannotation PBI_ResultType = Text\n\n")
    rel = []
    for ft, fc, tt, tc in RELATIONSHIPS:
        rel += [f"relationship {tag('rel', ft, fc, tt)}", f"\tfromColumn: {ft}.{fc}", f"\ttoColumn: {tt}.{tc}", ""]
    (d / "relationships.tmdl").write_text("\n".join(rel) + "\n")
    (d / "tables" / "dim_date.tmdl").write_text(dim_date_tmdl())
    for t in TABLES:
        (d / "tables" / f"{t}.tmdl").write_text(table_tmdl(t))
    (d / "tables" / "Measures.tmdl").write_text(measures_tmdl())


# ---------------------------------------------------------------- report

SCHEMA = "https://developer.microsoft.com/json-schemas/fabric/item/report/definition"


def lit(v):
    return {"expr": {"Literal": {"Value": v}}}


def field(entity, prop, measure=False):
    kind = "Measure" if measure else "Column"
    return {kind: {"Expression": {"SourceRef": {"Entity": entity}}, "Property": prop}}


def proj(entity, prop, measure=False, display=None):
    p = {"field": field(entity, prop, measure), "queryRef": f"{entity}.{prop}", "nativeQueryRef": display or prop}
    if display:
        p["displayName"] = display
    return p


def in_filter(name, entity, prop, values):
    lits = [[{"Literal": {"Value": v}}] for v in values]
    return {"name": name, "field": field(entity, prop), "type": "Categorical",
            "filter": {"Version": 2, "From": [{"Name": "f", "Entity": entity, "Type": 0}],
                       "Where": [{"Condition": {"In": {"Expressions": [
                           {"Column": {"Expression": {"SourceRef": {"Source": "f"}}, "Property": prop}}],
                           "Values": lits}}}]},
            "howCreated": "User", "isHiddenInViewMode": False}


def title(text):
    return {"title": [{"properties": {"show": lit("true"), "text": lit(f"'{text}'")}}]}


def visual(name, vtype, pos, roles=None, filters=None, title_text=None, objects=None):
    v = {"visualType": vtype}
    if roles:
        v["query"] = {"queryState": {role: {"projections": ps} for role, ps in roles.items()}}
    if objects:
        v["objects"] = objects
    if title_text:
        v["visualContainerObjects"] = title(title_text)
    v["drillFilterOtherVisuals"] = True
    out = {"$schema": f"{SCHEMA}/visualContainer/1.5.0/schema.json", "name": name,
           "position": {"x": pos[0], "y": pos[1], "z": pos[4], "height": pos[3], "width": pos[2], "tabOrder": pos[4]},
           "visual": v}
    if filters:
        out["filterConfig"] = {"filters": filters}
    return out


def textbox(name, text, pos, size="20pt"):
    v = visual(name, "textbox", pos)
    v["visual"]["objects"] = {"general": [{"properties": {"paragraphs": [{"textRuns": [
        {"value": text, "textStyle": {"fontWeight": "bold", "fontSize": size, "color": "#191919"}}]}]}}]}
    return v


def card(name, measure, pos, filters=None, label=None):
    return visual(name, "card", pos, {"Values": [proj("Measures", measure, True)]}, filters, label or measure)


M = "Measures"
SCB = "'Scheduled Commercial Banks'"
PAGES = [
    ("credit", "Bank credit", [
        textbox("credit_title", "Where Indian bank credit is growing", (24, 16, 900, 48, 0)),
        card("credit_level", "Bank Credit, Latest (Rs lakh cr)", (24, 80, 300, 110, 1000), label="Bank credit, Rs lakh crore"),
        card("credit_growth", "Bank Credit Growth, Latest %", (340, 80, 300, 110, 2000), label="Growth, year on year"),
        card("credit_added", "Bank Credit Added, Latest (Rs lakh cr)", (656, 80, 300, 110, 3000), label="Added in 12 months, Rs lakh crore"),
        visual("credit_trend", "lineChart", (24, 206, 700, 490, 4000),
               {"Category": [proj("dim_date", "month_start")], "Y": [proj(M, "Credit YoY Growth %", True)],
                "Series": [proj("dim_sector", "sector_name")]},
               [in_filter("f_main_sectors", "dim_sector", "sector_code", ["'1'", "'2'", "'3'", "'4'"])],
               "Year-on-year growth by main sector"),
        visual("credit_added_by_line", "clusteredBarChart", (740, 206, 516, 490, 5000),
               {"Category": [proj("dim_sector", "sector_name")], "Y": [proj(M, "Credit Added 12m, Latest (Rs lakh cr)", True)]},
               [in_filter("f_level2", "dim_sector", "level", ["2L"])],
               "Credit added in 12 months by line, Rs lakh crore"),
    ]),
    ("npa", "Bad loans", [
        textbox("npa_title", "How bad loans have moved", (24, 16, 900, 48, 0)),
        card("npa_latest", "Gross NPA Ratio, Latest (all banks) %", (24, 80, 300, 110, 1000), label="Gross NPA ratio, all banks"),
        card("npa_agri", "FSR GNPA Ratio, Latest %", (340, 80, 300, 110, 2000),
             [in_filter("f_agri", "fact_npa_fsr", "category", ["'Agriculture'"]),
              in_filter("f_agri_all", "fact_npa_fsr", "bank_group", ["'All SCBs'"])], "Farm loans, gross NPA ratio"),
        card("npa_agri_share", "Share of Bad Loans, Latest %", (656, 80, 300, 110, 3000),
             [in_filter("f_agri2", "fact_npa_fsr", "category", ["'Agriculture'"])], "Farm loans' share of bad loans"),
        visual("npa_trend", "lineChart", (24, 206, 610, 490, 4000),
               {"Category": [proj("fact_npa_bank_group", "fiscal_year")], "Y": [proj(M, "Gross NPA Ratio %", True)],
                "Series": [proj("dim_bank_group", "bank_group")]}, None, "Gross NPA ratio by bank group, end-March"),
        visual("npa_fsr_sectors", "lineChart", (650, 206, 606, 230, 5000),
               {"Category": [proj("fact_npa_fsr", "month_start", display="Half-year end")], "Y": [proj(M, "FSR GNPA Ratio %", True)],
                "Series": [proj("fact_npa_fsr", "category")]},
               [in_filter("f_broad", "fact_npa_fsr", "breakdown", ["'Broad sector'"]),
                in_filter("f_broad_all", "fact_npa_fsr", "bank_group", ["'All SCBs'"])],
               "Gross NPA ratio by sector, half-yearly (FSR)"),
        visual("npa_fsr_industry", "clusteredBarChart", (650, 450, 606, 246, 6000),
               {"Category": [proj("fact_npa_fsr", "category")], "Y": [proj(M, "FSR GNPA Ratio, Latest %", True)]},
               [in_filter("f_ind", "fact_npa_fsr", "breakdown", ["'Industry sub-sector'"]),
                in_filter("f_ind_all", "fact_npa_fsr", "bank_group", ["'All SCBs'"])],
               "Industry sub-sectors, latest half-year"),
    ]),
    ("rupee", "Rupee watch", [
        textbox("fx_title", "Rupee watch: FBIL reference rates and unusual moves", (24, 16, 900, 48, 0)),
        card("fx_usd", "INR per USD, Latest", (24, 80, 300, 110, 1000), label="Rupees per dollar, latest"),
        card("fx_alerts", "Rupee Alerts", (340, 80, 300, 110, 2000), label="Alert days since 2024"),
        card("fx_watches", "Rupee Watches", (656, 80, 300, 110, 3000), label="Watch days since 2024"),
        visual("fx_currency", "slicer", (972, 80, 284, 110, 3500), {"Values": [proj("fact_fx_rates", "currency")]},
               None, "Currency", {"data": [{"properties": {"mode": lit("'Basic'")}}],
                                  "selection": [{"properties": {"singleSelect": lit("true")}}]}),
        visual("fx_line", "lineChart", (24, 206, 760, 490, 4000),
               {"Category": [proj("fact_fx_rates", "date")], "Y": [proj(M, "INR per Unit", True)]}, None,
               "Rupees per unit (pick one currency)"),
        visual("fx_table", "tableEx", (800, 206, 456, 490, 5000),
               {"Values": [proj("fact_fx_flags", "date"), proj("fact_fx_flags", "currency"),
                           proj("fact_fx_flags", "move_pct"), proj("fact_fx_flags", "z"), proj("fact_fx_flags", "level")]},
               None, "Flagged days"),
    ]),
]


def write_report() -> None:
    rp = OUT / f"{NAME}.Report"
    d = rp / "definition"
    if d.exists():
        shutil.rmtree(d)
    (d / "pages").mkdir(parents=True)
    (rp / "definition.pbir").write_text(json.dumps({
        "version": "4.0", "datasetReference": {"byPath": {"path": f"../{NAME}.SemanticModel"}}}, indent=2) + "\n")
    (rp / ".platform").write_text(json.dumps({
        "$schema": "https://developer.microsoft.com/json-schemas/fabric/gitIntegration/platformProperties/2.0.0/schema.json",
        "metadata": {"type": "Report", "displayName": NAME},
        "config": {"version": "2.0", "logicalId": tag("report")}}, indent=2) + "\n")
    themes = rp / "StaticResources" / "SharedResources" / "BaseThemes"
    themes.mkdir(parents=True, exist_ok=True)
    shutil.copy(THEME, themes / "CY24SU10.json")
    (d / "version.json").write_text(json.dumps({"$schema": f"{SCHEMA}/versionMetadata/1.0.0/schema.json",
                                                "version": "2.0.0"}, indent=2) + "\n")
    (d / "report.json").write_text(json.dumps({
        "$schema": f"{SCHEMA}/report/1.2.0/schema.json",
        "themeCollection": {"baseTheme": {"name": "CY24SU10", "reportVersionAtImport": "5.61", "type": "SharedResources"}},
        "layoutOptimization": "None",
        "resourcePackages": [{"name": "SharedResources", "type": "SharedResources",
                              "items": [{"name": "CY24SU10", "path": "BaseThemes/CY24SU10.json", "type": "BaseTheme"}]}],
        "settings": {"useStylableVisualContainerHeader": True, "defaultDrillFilterOtherVisuals": True,
                     "allowChangeFilterTypes": True, "useEnhancedTooltips": True, "useDefaultAggregateDisplayName": True},
    }, indent=2) + "\n")
    (d / "pages" / "pages.json").write_text(json.dumps({
        "$schema": f"{SCHEMA}/pagesMetadata/1.0.0/schema.json", "pageOrder": [p[0] for p in PAGES],
        "activePageName": PAGES[0][0]}, indent=2) + "\n")
    for name, display, visuals in PAGES:
        pd_ = d / "pages" / name
        (pd_ / "visuals").mkdir(parents=True)
        (pd_ / "page.json").write_text(json.dumps({
            "$schema": f"{SCHEMA}/page/1.3.0/schema.json", "name": name, "displayName": display,
            "displayOption": "FitToPage", "height": 720, "width": 1280}, indent=2) + "\n")
        for v in visuals:
            (pd_ / "visuals" / v["name"]).mkdir()
            (pd_ / "visuals" / v["name"] / "visual.json").write_text(json.dumps(v, indent=2, ensure_ascii=False) + "\n")


def write_project() -> None:
    (OUT / f"{NAME}.pbip").write_text(json.dumps({
        "version": "1.0", "artifacts": [{"report": {"path": f"{NAME}.Report"}}],
        "settings": {"enableAutoRecovery": True}}, indent=2) + "\n")
    (OUT / ".gitignore").write_text("# Power BI Desktop's local files\n**/.pbi/localSettings.json\n**/.pbi/cache.abf\n")


def main():
    db = DEFAULT_DB if DEFAULT_DB.exists() else build()
    export_data(db)
    write_model()
    write_report()
    write_project()
    print(f"Wrote {OUT.relative_to(ROOT)}/")


if __name__ == "__main__":
    main()
