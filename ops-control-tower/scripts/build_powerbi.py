"""Write the Power BI project (PBIP: TMDL model + PBIR report) under powerbi/.

    python scripts/build_powerbi.py [--base-url URL]

Open powerbi/OpsControlTower.pbip in Power BI Desktop and press Refresh. The model reads the CSVs
in data/ from GitHub through the BaseUrl parameter.
"""
from __future__ import annotations

import argparse
import json
import shutil
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "powerbi"
NAME = "OpsControlTower"
BASE_URL = "https://raw.githubusercontent.com/akanksha-ghadage/AI-projects/main/ops-control-tower/"
THEME = Path(__file__).with_name("powerbi_base_theme_CY24SU10.json")


def tag(*parts) -> str:
    """Stable lineage tags, so regenerating the files gives a clean diff."""
    return str(uuid.uuid5(uuid.NAMESPACE_URL, "ops-control-tower/" + "/".join(parts)))


# ---------------------------------------------------------------- semantic model
S, I, D, T = "string", "int64", "double", "dateTime"
PQ = {S: "type text", I: "Int64.Type", D: "type number", T: "type date"}
FMT = {I: "0", D: "#,0.00", T: "dd mmm yyyy", S: None}
# table -> columns as name:type, in the order of the CSV header
_SPEC = {
    "fact_orders": "order_id:I customer_id:I order_ts:S order_date:T ship_date:T promised_date:T ship_mode:S "
                   "promised_days:I actual_days:I order_status:S market:S region:S country:S segment:S "
                   "is_cancelled:I is_late:I comparable:I line_count:I net_sales:D profit:D",
    "fact_order_lines": "line_id:I order_id:I product_id:I quantity:I gross_sales:D discount:D net_sales:D profit:D",
    "dim_product": "product_id:I product_name:S category:S department:S",
    "mart_promise": "ship_mode:S promise_days:I late_rate:D",
    "mart_same_day_cutoff": "ordered:S orders:I late_rate:D",
    "dq_checks": "id:S severity:S rule:S failing:I",
}
TABLES = {name: [(c, {"S": S, "I": I, "D": D, "T": T}[t]) for c, t in (item.split(":") for item in spec.split())]
          for name, spec in _SPEC.items()}

DIM_DATE_M = """let
    Days = List.Dates(#date(2015, 1, 1), Duration.Days(#date(2018, 2, 28) - #date(2015, 1, 1)) + 1, #duration(1, 0, 0, 0)),
    AsTable = Table.FromList(Days, Splitter.SplitByNothing(), {"date"}),
    Typed = Table.TransformColumnTypes(AsTable, {{"date", type date}}),
    AddMonth = Table.AddColumn(Typed, "month_start", each Date.StartOfMonth([date]), type date)
in
    AddMonth"""

# "Measures" is a reserved table name: Power BI Desktop refuses to open the project with it.
MEASURE_TABLE = "_Measures"
SHIPPED = "fact_orders[is_cancelled] = 0"
MEASURES = [
    ("Orders", "COUNTROWS ( fact_orders )", "#,0", "Orders", "All orders, including cancelled."),
    ("Shipped Orders", f"CALCULATE ( [Orders], {SHIPPED} )", "#,0", "Delivery", "Orders that were not cancelled."),
    ("Late Orders", f"CALCULATE ( SUM ( fact_orders[is_late] ), {SHIPPED} )", "#,0", "Delivery", "Shipped orders that missed the promised date."),
    ("On Time %", "DIVIDE ( [Shipped Orders] - [Late Orders], [Shipped Orders] )", "0.0%", "Delivery", "Share of shipped orders that met the promise."),
    ("Late %", "DIVIDE ( [Late Orders], [Shipped Orders] )", "0.0%", "Delivery", "Share of shipped orders that missed the promise."),
    ("Late Sales", f"CALCULATE ( SUM ( fact_orders[net_sales] ), {SHIPPED}, fact_orders[is_late] = 1 )", "#,0", "Delivery", "Net sales on late orders."),
    ("Avg Shipping Days", f"CALCULATE ( AVERAGE ( fact_orders[actual_days] ), {SHIPPED} )", "0.0", "Delivery", "Average days from order to shipment."),
    ("Avg Promised Days", f"CALCULATE ( AVERAGE ( fact_orders[promised_days] ), {SHIPPED} )", "0.0", "Delivery", "Average days promised."),
    ("Net Sales", "SUM ( fact_order_lines[net_sales] )", "#,0", "Money", "Sales after discount."),
    ("Profit", "SUM ( fact_order_lines[profit] )", "#,0", "Money", "Profit on the lines."),
    ("Late % at Promise", "AVERAGE ( mart_promise[late_rate] )", "0%", "Root cause", "Late share if this mode promised this many days."),
    ("Same Day Late %", "AVERAGE ( mart_same_day_cutoff[late_rate] )", "0%", "Root cause", "Late share of Same Day orders by order time."),
]
RELATIONSHIPS = [
    ("fact_orders", "order_date", "dim_date", "date"),
    ("fact_order_lines", "order_id", "fact_orders", "order_id"),
    ("fact_order_lines", "product_id", "dim_product", "product_id"),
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
    cols = TABLES[table]
    types = ", ".join(f'{{"{c}", {PQ[t]}}}' for c, t in cols)
    return "\n".join([
        "let",
        f'    Source = Csv.Document(Web.Contents(BaseUrl & "data/{table}.csv"), [Delimiter = ",", Encoding = 65001, QuoteStyle = QuoteStyle.Csv]),',
        "    Promoted = Table.PromoteHeaders(Source, [PromoteAllScalars = true]),",
        f'    Typed = Table.TransformColumnTypes(Promoted, {{{types}}}, "en-US")',
        "in",
        "    Typed"])


def table_tmdl(table: str, cols, m: str) -> str:
    body = [f"table {table}", f"\tlineageTag: {tag(table)}", ""]
    body += [_column(table, c, t, FMT[t], False) for c, t in cols]
    body += [f"\tpartition {table} = m", "\t\tmode: import", "\t\tsource =", _m_block(m), "",
             "\tannotation PBI_ResultType = Table", ""]
    return "\n".join(body)


def measures_tmdl() -> str:
    body = [f"table {MEASURE_TABLE}", f"\tlineageTag: {tag('Measures')}", ""]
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
             f"\tpartition {MEASURE_TABLE} = calculated", "\t\tmode: import", "\t\tsource = ```", "\t\t\t\t{0}", "\t\t\t\t```", ""]
    return "\n".join(body)


def write_model(base_url: str) -> None:
    sm = OUT / f"{NAME}.SemanticModel"
    d = sm / "definition"
    (d / "tables").mkdir(parents=True, exist_ok=True)
    (sm / "definition.pbism").write_text(json.dumps({"version": "4.1", "settings": {}}, indent=2) + "\n")
    (sm / ".platform").write_text(json.dumps({
        "$schema": "https://developer.microsoft.com/json-schemas/fabric/gitIntegration/platformProperties/2.0.0/schema.json",
        "metadata": {"type": "SemanticModel", "displayName": NAME},
        "config": {"version": "2.0", "logicalId": tag("semantic-model")}}, indent=2) + "\n")
    (d / "database.tmdl").write_text("database\n\tcompatibilityLevel: 1567\n\n")
    tables = ["dim_date", *TABLES, MEASURE_TABLE]
    model = ["model Model", "\tculture: en-US", "\tdefaultPowerBIDataSourceVersion: powerBI_V3",
             "\tdiscourageImplicitMeasures", "\tsourceQueryCulture: en-US", "\tdataAccessOptions",
             "\t\tlegacyRedirects", "\t\treturnErrorValuesAsNull", "",
             "annotation __PBI_TimeIntelligenceEnabled = 0", "",
             f"annotation PBI_QueryOrder = {json.dumps(['BaseUrl', *tables[:-1]])}", ""]
    model += [f"ref table {t}" for t in tables] + [""]
    (d / "model.tmdl").write_text("\n".join(model))
    (d / "expressions.tmdl").write_text(
        f'expression BaseUrl = "{base_url}" meta [IsParameterQuery=true, Type="Text", IsParameterQueryRequired=true]\n'
        f"\tlineageTag: {tag('BaseUrl')}\n\n\tannotation PBI_ResultType = Text\n\n")
    rel = []
    for ft, fc, tt, tc in RELATIONSHIPS:
        rel += [f"relationship {tag('rel', ft, fc, tt)}", f"\tfromColumn: {ft}.{fc}", f"\ttoColumn: {tt}.{tc}", ""]
    (d / "relationships.tmdl").write_text("\n".join(rel) + "\n")
    (d / "tables" / "dim_date.tmdl").write_text(table_tmdl("dim_date", [("date", T), ("month_start", T)], DIM_DATE_M))
    for t, cols in TABLES.items():
        (d / "tables" / f"{t}.tmdl").write_text(table_tmdl(t, cols, csv_m(t)))
    (d / "tables" / f"{MEASURE_TABLE}.tmdl").write_text(measures_tmdl())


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


def before_filter(name, entity, prop, day):
    """Keep dates before day (yyyy-mm-dd)."""
    column = {"Column": {"Expression": {"SourceRef": {"Source": "d"}}, "Property": prop}}
    return {"name": name, "field": field(entity, prop), "type": "Advanced",
            "filter": {"Version": 2, "From": [{"Name": "d", "Entity": entity, "Type": 0}],
                       "Where": [{"Condition": {"Comparison": {
                           "ComparisonKind": 3, "Left": column,
                           "Right": {"Literal": {"Value": f"datetime'{day}T00:00:00'"}}}}}]},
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
    # Whole numbers, not 55K; the title already names the card, so the label under the number is off.
    objects = {"labels": [{"properties": {"labelDisplayUnits": lit("1D")}}],
               "categoryLabels": [{"properties": {"show": lit("false")}}]}
    return visual(name, "card", pos, {"Values": [proj(MEASURE_TABLE, measure, True)]}, filters, label or measure, objects)


M = MEASURE_TABLE
TREND_ONLY = in_filter("f_comparable", "fact_orders", "comparable", ["1L"])
# October 2017 has one comparable day (55 orders), which would draw a false jump at the end of the line.
FULL_MONTHS = before_filter("f_full_months", "dim_date", "month_start", "2017-10-01")
PAGES = [
    ("tower", "Control tower", [
        textbox("t_title", "Are we shipping on the day we promised?", (24, 16, 900, 48, 0)),
        card("t_orders", "Shipped Orders", (24, 80, 300, 110, 1000), [TREND_ONLY], "Orders shipped"),
        card("t_ontime", "On Time %", (340, 80, 300, 110, 2000), [TREND_ONLY], "On time"),
        card("t_late", "Late Orders", (656, 80, 300, 110, 3000), [TREND_ONLY], "Late orders"),
        card("t_late_sales", "Late Sales", (972, 80, 284, 110, 3500), [TREND_ONLY], "Sales on late orders"),
        visual("t_trend", "lineChart", (24, 206, 700, 240, 4000),
               {"Category": [proj("dim_date", "month_start")], "Y": [proj(M, "On Time %", True)]},
               [TREND_ONLY, FULL_MONTHS], "On-time rate by month"),
        visual("t_mode", "clusteredBarChart", (24, 456, 700, 240, 5000),
               {"Category": [proj("fact_orders", "ship_mode")], "Y": [proj(M, "Late %", True)]},
               [TREND_ONLY], "Late share by shipping mode"),
        visual("t_region", "clusteredBarChart", (740, 206, 516, 490, 6000),
               {"Category": [proj("fact_orders", "region")], "Y": [proj(M, "Late Sales", True)]},
               [TREND_ONLY], "Sales on late orders by region"),
    ]),
    ("cause", "Root cause", [
        textbox("c_title", "The delivery promise is wrong, not one region or product", (24, 16, 1100, 48, 0)),
        visual("c_promise", "lineChart", (24, 80, 760, 360, 1000),
               {"Category": [proj("mart_promise", "promise_days")], "Y": [proj(M, "Late % at Promise", True)],
                "Series": [proj("mart_promise", "ship_mode")]}, None, "Late share if the promise were N days"),
        visual("c_cutoff", "clusteredColumnChart", (800, 80, 456, 360, 2000),
               {"Category": [proj("mart_same_day_cutoff", "ordered")], "Y": [proj(M, "Same Day Late %", True)]},
               None, "Same Day orders: late share by order time"),
        visual("c_table", "tableEx", (24, 456, 1232, 240, 3000),
               {"Values": [proj("fact_orders", "ship_mode"), proj(M, "Shipped Orders", True),
                           proj(M, "Avg Promised Days", True), proj(M, "Avg Shipping Days", True),
                           proj(M, "Late %", True), proj(M, "Late Sales", True)]},
               [TREND_ONLY], "Promise against what happens"),
    ]),
    ("checks", "Data checks", [
        textbox("q_title", "What was checked, and what this data cannot tell you", (24, 16, 900, 48, 0)),
        visual("q_table", "tableEx", (24, 80, 1232, 600, 1000),
               {"Values": [proj("dq_checks", "id"), proj("dq_checks", "severity"), proj("dq_checks", "rule"),
                           proj("dq_checks", "failing")]}, None, "Data checks (FAIL rules must show 0)"),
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


def main() -> None:
    parser = argparse.ArgumentParser(description="Write the Power BI project.")
    parser.add_argument("--base-url", default=BASE_URL)
    write_model(parser.parse_args().base_url)
    write_report()
    write_project()
    print(f"Wrote {OUT.relative_to(ROOT)}/")


if __name__ == "__main__":
    main()
