"""Altair charts. Colours: validated categorical slots 1-4 (fixed order, by entity, never by rank).
Light-surface contrast for slots 2-4 is below 3:1, so every chart has a legend, a hover tooltip
and a table view on the page."""

import altair as alt
import pandas as pd

INK = "#191919"
MUTED = "#666666"
GRID = "#ececec"
SLOTS = ["#257de0", "#f47230", "#00b894", "#f2a600"]
SINGLE = SLOTS[0]
SECTORS = ["Agriculture and allied activities", "Industry", "Services", "Personal loans"]
BANK_GROUPS = ["Public Sector Banks", "Private Sector Banks", "Foreign Banks", "Small Finance Banks"]
SECTOR_SCALE = alt.Scale(domain=SECTORS, range=SLOTS)
GROUP_SCALE = alt.Scale(domain=["Scheduled Commercial Banks", *BANK_GROUPS], range=[INK, *SLOTS])


def finish(chart):
    return (
        chart.configure_view(stroke=None)
        .configure_axis(labelColor=MUTED, titleColor=INK, gridColor=GRID, domain=False, ticks=False,
                        labelFontSize=11, titleFontSize=12, titlePadding=8)
        .configure_legend(labelColor=MUTED, titleColor=INK, orient="top", labelFontSize=11, title=None)
        .configure(background="transparent")
    )


def _line_with_labels(df, x, y, series, scale, y_title, fmt=".1f", height=320, xfmt="%b %y", tipfmt="%b %Y"):
    hover = alt.selection_point(fields=[x], nearest=True, on="pointerover", empty=False, clear="pointerout")
    base = alt.Chart(df).encode(
        x=alt.X(f"{x}:T", title=None, axis=alt.Axis(format=xfmt, labelAngle=0, tickCount=8)),
        y=alt.Y(f"{y}:Q", title=y_title),
        color=alt.Color(f"{series}:N", scale=scale, legend=alt.Legend(orient="top", title=None, labelLimit=260)),
    )
    lines = base.mark_line(strokeWidth=2)
    rule = alt.Chart(df).mark_rule(color="#bbbbbb").encode(
        x=f"{x}:T",
        opacity=alt.condition(hover, alt.value(1), alt.value(0)),
        tooltip=[alt.Tooltip(f"{x}:T", title="Date", format=tipfmt)],
    ).add_params(hover)
    points = base.mark_point(size=70, filled=True, stroke="white", strokeWidth=2).encode(
        opacity=alt.condition(hover, alt.value(1), alt.value(0)),
        tooltip=[alt.Tooltip(f"{x}:T", title="Date", format=tipfmt), alt.Tooltip(f"{series}:N", title="Series"),
                 alt.Tooltip(f"{y}:Q", title=y_title, format=fmt)],
    )
    return (lines + rule + points).properties(height=height)


def sector_growth_trend(df):
    d = df[df["sector_name"].isin(SECTORS)]
    return finish(_line_with_labels(d, "data_month", "yoy_growth_pct", "sector_name", SECTOR_SCALE,
                                    "Year-on-year growth, %"))


def npa_trend(df):
    d = df.copy()
    d["year"] = pd.to_datetime(d["year_end_march"].astype(str) + "-03-31")
    return finish(_line_with_labels(d, "year", "gnpa_ratio_pct", "bank_group", GROUP_SCALE,
                                    "Gross NPA ratio, % of gross advances", height=340,
                                    xfmt="Mar %Y", tipfmt="March %Y"))


def ranked_bars(df, value, label, title, fmt=",.0f", height=None):
    d = df.sort_values(value, ascending=False)
    height = height or max(150, 30 * len(d))
    bars = alt.Chart(d).mark_bar(color=SINGLE, cornerRadiusEnd=4, height={"band": 0.72}).encode(
        y=alt.Y(f"{label}:N", sort=None, title=None, axis=alt.Axis(labelLimit=230, labelOverlap=False)),
        x=alt.X(f"{value}:Q", title=title),
        tooltip=[alt.Tooltip(f"{label}:N", title="Line"), alt.Tooltip(f"{value}:Q", title=title, format=fmt)],
    )
    text = bars.mark_text(align="left", dx=4, color=INK, fontSize=11).encode(
        text=alt.Text(f"{value}:Q", format=fmt))
    return finish((bars + text).properties(height=height))


def share_bars(df):
    """Share of sector-wise credit, one bar per sector, latest month vs a year earlier."""
    bars = alt.Chart(df).mark_bar(cornerRadiusEnd=4).encode(
        y=alt.Y("sector_name:N", title=None, sort=SECTORS),
        yOffset=alt.YOffset("period:N", sort=["A year earlier", "Latest"]),
        x=alt.X("share:Q", title="Share of sector-wise credit, %"),
        color=alt.Color("period:N", scale=alt.Scale(domain=["A year earlier", "Latest"], range=["#a9c9ee", SINGLE]),
                        legend=alt.Legend(orient="top", title=None)),
        tooltip=[alt.Tooltip("sector_name:N", title="Sector"), alt.Tooltip("period:N", title="Period"),
                 alt.Tooltip("share:Q", title="Share, %", format=".1f")],
    )
    text = bars.mark_text(align="left", dx=4, color=INK, fontSize=11).encode(text=alt.Text("share:Q", format=".1f"))
    return finish((bars + text).properties(height=260))


STATUS_SCALE = alt.Scale(domain=["Watch", "Alert"], range=["#fbb315", "#dc3c3d"])
STATUS_SHAPES = alt.Scale(domain=["Watch", "Alert"], range=["triangle-up", "diamond"])


def fx_chart(scored, currency):
    """Rupee rate for one currency, with unusual days marked. Status colours carry state, and
    shape plus legend label repeat it so colour never carries it alone."""
    df = scored[scored["currency"] == currency].copy()
    df["date"] = pd.to_datetime(df["date"])
    df["Level"] = df["level"].map({"watch": "Watch", "alert": "Alert"})
    tips = [alt.Tooltip("date:T", title="Date", format="%d %b %Y"),
            alt.Tooltip("inr_per_unit:Q", title="₹ per unit", format=".4f"),
            alt.Tooltip("move_pct:Q", title="Daily move %", format="+.2f"),
            alt.Tooltip("z:Q", title="z-score", format=".1f")]
    base = alt.Chart(df).encode(x=alt.X("date:T", title=None, axis=alt.Axis(format="%b %y")))
    line = base.mark_line(color=SINGLE, strokeWidth=2).encode(
        y=alt.Y("inr_per_unit:Q", title=f"₹ per {currency}", scale=alt.Scale(zero=False)), tooltip=tips)
    marks = base.transform_filter("datum.Level != null").mark_point(size=140, filled=True, opacity=1, stroke="white", strokeWidth=1).encode(
        y="inr_per_unit:Q",
        color=alt.Color("Level:N", scale=STATUS_SCALE, legend=alt.Legend(title=None, symbolSize=140, orient="top")),
        shape=alt.Shape("Level:N", scale=STATUS_SHAPES, legend=None), tooltip=tips + [alt.Tooltip("Level:N")])
    return finish((line + marks).properties(height=320))


def fsr_sector_trend(df):
    """FSR broad-sector GNPA ratios by half-year. Filled points were printed by RBI; hollow ones
    were read from the chart bars (about +/-0.1 pp)."""
    d = df.copy()
    d["sector"] = d["category"].replace({"Agriculture": "Agriculture and allied activities"})
    d["printed"] = d["value_source"].eq("printed")
    d["label"] = pd.to_datetime(d["half_year_end"]).dt.strftime("%b %Y")
    enc = dict(
        x=alt.X("label:O", title=None, sort=alt.SortField("half_year_end"), axis=alt.Axis(labelAngle=0)),
        y=alt.Y("gnpa_ratio_pct:Q", title="Gross NPA ratio, %"),
        color=alt.Color("sector:N", scale=SECTOR_SCALE, legend=alt.Legend(orient="top", title=None, labelLimit=260)),
    )
    tip = [alt.Tooltip("half_year_end:T", title="Half-year end", format="%b %Y"), alt.Tooltip("sector:N", title="Sector"),
           alt.Tooltip("gnpa_ratio_pct:Q", title="Gross NPA ratio, %", format=".1f"),
           alt.Tooltip("value_source:N", title="Value"), alt.Tooltip("report:N", title="From")]
    lines = alt.Chart(d).mark_line(strokeWidth=2).encode(**enc)
    pts = alt.Chart(d).mark_point(size=80, strokeWidth=2).encode(
        **enc, fill=alt.condition("datum.printed", alt.Color("sector:N", scale=SECTOR_SCALE, legend=None),
                                  alt.value("white")),
        tooltip=tip)
    return finish((lines + pts).properties(height=320))
