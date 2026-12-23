"""Build excel/Ops_MIS.xlsx: a formula-driven monthly MIS plus today's exception list.

    python scripts/build_excel.py

Every number on the Dashboard is a COUNTIFS or SUMIFS over the Orders sheet, so it recalculates
when the month changes or when the Orders sheet is refreshed.
"""
import sys
from pathlib import Path

import duckdb
from openpyxl import Workbook
from openpyxl.formatting.rule import CellIsRule
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.worksheet.datavalidation import DataValidation

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
import daily_check  # noqa: E402

OUT = ROOT / "excel" / "Ops_MIS.xlsx"
MONTHS = ("2017-07-01", "2017-08-01", "2017-09-01")
# Order of these columns is fixed: excel/orders_query.pq returns the same ones.
COLUMNS = ["order_id", "month", "order_date", "promised_date", "ship_date", "ship_mode", "market",
           "region", "is_cancelled", "is_late", "net_sales"]
MODES = ["First Class", "Second Class", "Same Day", "Standard Class"]
HEAD_FONT, HEAD_FILL = Font(bold=True, color="FFFFFF"), PatternFill("solid", fgColor="1F3864")


def header(ws, row, values):
    for i, value in enumerate(values, 1):
        cell = ws.cell(row, i, value)
        cell.font, cell.fill = HEAD_FONT, HEAD_FILL
        cell.alignment = Alignment(wrap_text=True, vertical="center")


def month_rows():
    query = f"""
        SELECT order_id, date_trunc('month', order_date)::DATE AS month, order_date, promised_date,
               ship_date, ship_mode, market, trim(region) AS region, is_cancelled, is_late, net_sales
        FROM read_csv('{(ROOT / 'data' / 'fact_orders.csv').as_posix()}', header = true)
        WHERE order_date BETWEEN DATE '{MONTHS[0]}' AND DATE '2017-09-30'
        ORDER BY order_id"""
    return duckdb.sql(query).fetchall()


def block(ws, top, label, field_column, keys):
    """A table of orders, late orders, on-time rate and late sales for each key."""
    header(ws, top, [label, "Shipped orders", "Late orders", "On time %", "Sales on late orders"])
    for row, key in enumerate(keys, top + 1):
        where = f"Orders!$B:$B,$B$3,Orders!${field_column}:${field_column},$A{row},Orders!$I:$I,0"
        ws.cell(row, 1, key)
        ws.cell(row, 2, f"=COUNTIFS({where})").number_format = "#,##0"
        ws.cell(row, 3, f"=COUNTIFS({where},Orders!$J:$J,1)").number_format = "#,##0"
        ws.cell(row, 4, f'=IFERROR(1-C{row}/B{row},"-")').number_format = "0.0%"
        ws.cell(row, 5, f"=SUMIFS(Orders!$K:$K,{where},Orders!$J:$J,1)").number_format = "#,##0"
    last = top + len(keys)
    ws.conditional_formatting.add(f"D{top + 1}:D{last}", CellIsRule(
        operator="lessThan", formula=["0.5"], fill=PatternFill("solid", fgColor="F8CBAD")))
    return last


def main() -> None:
    rows = month_rows()
    wb = Workbook()

    dash = wb.active
    dash.title = "Dashboard"
    dash["A1"] = "Operations MIS: are we shipping on the day we promised?"
    dash["A1"].font = Font(bold=True, size=16)
    dash["A3"] = "Month (pick one)"
    dash["A3"].font = Font(bold=True)
    months = sorted({r[1] for r in rows})
    dash["B3"] = months[-1]
    dash["B3"].number_format = "mmm yyyy"
    dash["B3"].fill = PatternFill("solid", fgColor="FFF2CC")
    for i, month in enumerate(months, 1):
        dash.cell(i, 8, month).number_format = "mmm yyyy"
    dash.column_dimensions["H"].hidden = True
    picker = DataValidation(type="list", formula1=f"$H$1:$H${len(months)}")
    dash.add_data_validation(picker)
    picker.add("B3")

    header(dash, 5, ["Shipped orders", "Late orders", "On time %", "Sales on late orders", "Cancelled orders"])
    where = "Orders!$B:$B,$B$3,Orders!$I:$I,0"
    dash["A6"] = f"=COUNTIFS({where})"
    dash["B6"] = f"=COUNTIFS({where},Orders!$J:$J,1)"
    dash["C6"] = '=IFERROR(1-B6/A6,"-")'
    dash["D6"] = f"=SUMIFS(Orders!$K:$K,{where},Orders!$J:$J,1)"
    dash["E6"] = "=COUNTIFS(Orders!$B:$B,$B$3,Orders!$I:$I,1)"
    for cell, fmt in zip("ABCDE", ["#,##0", "#,##0", "0.0%", "#,##0", "#,##0"]):
        dash[f"{cell}6"].number_format = fmt
        dash[f"{cell}6"].font = Font(bold=True, size=14)

    last = block(dash, 8, "Ship mode", "F", MODES)
    block(dash, last + 2, "Region", "H", sorted({r[7] for r in rows}))
    for column, width in zip("ABCDE", [22, 16, 14, 14, 22]):
        dash.column_dimensions[column].width = width

    orders = daily_check.load_orders()
    as_of = daily_check.REPLAY_END
    due = daily_check.exceptions(orders, as_of)
    todo = wb.create_sheet("Exceptions")
    todo["A1"] = f"Overdue and due orders on the morning of {as_of:%d %b %Y} (oldest and biggest first)"
    todo["A1"].font = Font(bold=True)
    header(todo, 2, ["Order", "Ship mode", "Market", "Region", "Ordered", "Promised", "Days overdue",
                     "Sales", "Action", "Owner", "Remark"])
    for r in due.itertuples(index=False):
        todo.append([r.order_id, r.ship_mode, r.market, r.region.strip(), r.order_date.date(),
                     r.promised_date.date(), r.days_overdue, r.net_sales, r.action])
    for row in todo.iter_rows(min_row=3):
        row[4].number_format = row[5].number_format = "dd-mmm-yy"
        row[7].number_format = "#,##0"
    for column, width in zip("ABCDEFGHIJK", [10, 16, 14, 20, 11, 11, 9, 10, 40, 14, 24]):
        todo.column_dimensions[column].width = width
    todo.freeze_panes = "A3"
    todo.auto_filter.ref = f"A2:K{todo.max_row}"

    data = wb.create_sheet("Orders")
    header(data, 1, COLUMNS)
    for r in rows:
        data.append(list(r))
    for row in data.iter_rows(min_row=2):
        row[1].number_format = "mmm yyyy"
        for cell in row[2:5]:
            cell.number_format = "dd-mmm-yy"
    for column in "ABCDEFGHIJK":
        data.column_dimensions[column].width = 15
    data.freeze_panes = "A2"

    OUT.parent.mkdir(exist_ok=True)
    wb.save(OUT)
    print(f"Wrote {OUT.relative_to(ROOT)}: {len(rows)} orders, {len(due)} exceptions")


if __name__ == "__main__":
    main()
