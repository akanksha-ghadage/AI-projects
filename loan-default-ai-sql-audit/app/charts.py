import altair as alt
import pandas as pd

from src.settings import DELAY_BANDS, LIMIT_BANDS

INK = "#172c27"
MUTED = "#4e645d"
TEAL = "#226c55"
BLUE = "#426980"
MINT = "#e5f1e8"
GRID = "#dce5dc"
RUST = "#a84c31"


def format_chart(chart):
    return (
        chart.configure_view(stroke=None)
        .configure_axis(labelColor=MUTED, titleColor=INK, gridColor=GRID, domain=False, ticks=False,
                        labelFontSize=11, titleFontSize=12, titlePadding=9)
        .configure_legend(labelColor=MUTED, titleColor=INK, labelFontSize=11, titleFontSize=11)
        .configure(background="transparent")
    )


def risk_matrix(frame):
    pointer = alt.selection_point(name="cohort", fields=["limit_band", "delay_band"], toggle=False)
    matrix = alt.Chart(frame).encode(
        x=alt.X("delay_band:N", title="Months with a positive delay", sort=DELAY_BANDS,
                axis=alt.Axis(labelAngle=0, labelOverlap=False, labelPadding=8,
                              labelExpr="split(datum.label, ' ')[0]"),
                scale=alt.Scale(paddingInner=0.10, paddingOuter=0.045)),
        y=alt.Y("limit_band:N", title=None, sort=LIMIT_BANDS,
                axis=alt.Axis(labelLimit=145, labelPadding=8, labelOverlap=False),
                scale=alt.Scale(paddingInner=0.13, paddingOuter=0.065)),
    )
    tiles = matrix.mark_rect(cornerRadius=7).encode(
        color=alt.Color("default_rate:Q", title="Default rate", scale=alt.Scale(
            domain=[0, 0.65], range=["#e6f4e8", "#a2ceb8", "#4e9179", "#165343"]
        ), legend=None),
        opacity=alt.condition(alt.datum.in_scope, alt.value(1), alt.value(0.26)),
    )
    labels = matrix.mark_text(fontSize=13, fontWeight=700).encode(
        text=alt.Text("default_rate:Q", format=".1%"),
        color=alt.condition("datum.in_scope && datum.default_rate > 0.40", alt.value("#ffffff"), alt.value(INK)),
    )
    target = matrix.mark_rect(opacity=0.01, color=INK, cursor="pointer", cornerRadius=7).encode(
        tooltip=[
            alt.Tooltip("limit_band:N", title="Credit limit"),
            alt.Tooltip("delay_band:N", title="Delayed months"),
            alt.Tooltip("accounts:Q", title="Accounts", format=","),
            alt.Tooltip("defaults:Q", title="Defaults", format=","),
            alt.Tooltip("default_rate:Q", title="Default rate", format=".2%"),
        ],
    ).add_params(pointer)
    return format_chart((tiles + labels + target).properties(height=251))


def segment_chart(frame, baseline):
    order = frame["segment"].tolist()
    bars = alt.Chart(frame).mark_bar(color=TEAL, cornerRadiusEnd=5, size=22).encode(
        x=alt.X("default_rate:Q", title="Next-month default rate", axis=alt.Axis(format=".0%")),
        y=alt.Y("segment:N", title=None, sort=order),
        tooltip=[
            alt.Tooltip("segment:N", title="Segment"),
            alt.Tooltip("accounts:Q", title="Accounts", format=","),
            alt.Tooltip("defaults:Q", title="Defaults", format=","),
            alt.Tooltip("default_rate:Q", title="Default rate", format=".2%"),
            alt.Tooltip("lower_95:Q", title="95% interval, lower", format=".2%"),
            alt.Tooltip("upper_95:Q", title="95% interval, upper", format=".2%"),
        ],
    )
    line = alt.Chart(pd.DataFrame({"portfolio_rate": [baseline]})).mark_rule(
        color=INK, strokeDash=[5, 5], size=1.5
    ).encode(x="portfolio_rate:Q")
    return format_chart((bars + line).properties(height=166))


def history_chart(frame):
    return format_chart(
        alt.Chart(frame).mark_line(color=TEAL, strokeWidth=2.5,
                                   point=alt.OverlayMarkDef(filled=True, size=58, color=TEAL)).encode(
            x=alt.X("yearmonth(activity_month):T", title="Activity month", axis=alt.Axis(format="%b")),
            y=alt.Y("delay_rate:Q", title="Share with positive delay", axis=alt.Axis(format=".0%")),
            tooltip=[
                alt.Tooltip("yearmonth(activity_month):T", title="Month", format="%b %Y"),
                alt.Tooltip("delayed_account_months:Q", title="Accounts with delay", format=","),
                alt.Tooltip("delay_rate:Q", title="Share with delay", format=".2%"),
            ],
        ).properties(height=166)
    )


def capture_chart(scores, review_percent):
    trajectory = scores[["cumulative_default_capture"]].copy()
    trajectory["share_reviewed"] = scores["decile"] / 10
    trajectory.loc[-1] = [0.0, 0.0]
    ranked = alt.Chart(trajectory).mark_line(color=TEAL, strokeWidth=3, point=True).encode(
        x=alt.X("share_reviewed:Q", title="Holdout reviewed", axis=alt.Axis(format=".0%", tickCount=6)),
        y=alt.Y("cumulative_default_capture:Q", title="Defaults captured", axis=alt.Axis(format=".0%", tickCount=6)),
        tooltip=[
            alt.Tooltip("share_reviewed:Q", title="Holdout reviewed", format=".0%"),
            alt.Tooltip("cumulative_default_capture:Q", title="Defaults captured", format=".1%"),
        ],
    )
    reference = pd.DataFrame({"reviewed": [0, 1], "capture": [0, 1]})
    random = alt.Chart(reference).mark_line(color=MUTED, strokeDash=[5, 4]).encode(x="reviewed:Q", y="capture:Q")
    focus = ranked.mark_point(color=RUST, filled=True, size=125).transform_filter(
        f"abs(datum.share_reviewed - {review_percent / 100}) < 0.000001"
    )
    return format_chart((random + ranked + focus).properties(height=230))


def calibration_chart(scores):
    data = scores.melt(
        id_vars=["decile"], value_vars=["observed_default_rate", "average_prediction"],
        var_name="series", value_name="default_rate",
    )
    data["series"] = data["series"].map(
        {"observed_default_rate": "Observed default rate", "average_prediction": "Mean model score"}
    )
    return format_chart(
        alt.Chart(data).mark_line(point=True).encode(
            x=alt.X("decile:O", title="Risk decile (1 = highest)", axis=alt.Axis(labelAngle=0)),
            y=alt.Y("default_rate:Q", title="Probability or rate", axis=alt.Axis(format=".0%", tickCount=4)),
            color=alt.Color("series:N", title=None, scale=alt.Scale(
                domain=["Observed default rate", "Mean model score"], range=[TEAL, BLUE]
            ), legend=alt.Legend(orient="top")),
            strokeDash=alt.StrokeDash("series:N", legend=None),
            tooltip=[
                alt.Tooltip("decile:O", title="Decile"),
                alt.Tooltip("series:N", title="Series"),
                alt.Tooltip("default_rate:Q", title="Rate", format=".2%"),
            ],
        ).properties(height=205)
    )


def error_chart(counts):
    data = pd.DataFrame([
        {"Error type": name, "Phase": phase, "Questions": values[key]}
        for name, values in counts.items()
        for phase, key in (("Raw schema", "raw"), ("Documented views", "semantic"))
    ])
    order = [name for name in sorted(counts, key=lambda name: -sum(counts[name].values()))]
    return format_chart(
        alt.Chart(data).mark_bar(cornerRadiusEnd=4).encode(
            x=alt.X("Questions:Q", axis=alt.Axis(tickMinStep=1)),
            y=alt.Y("Error type:N", title=None, sort=order, axis=alt.Axis(labelLimit=232)),
            yOffset=alt.YOffset("Phase:N", sort=["Raw schema", "Documented views"]),
            color=alt.Color("Phase:N", title=None, scale=alt.Scale(
                domain=["Raw schema", "Documented views"], range=[BLUE, TEAL]
            ), legend=alt.Legend(orient="top")),
            tooltip=["Error type", "Phase", "Questions"],
        ).properties(height=265)
    )


def call_chart(curves, labels, calls):
    order = list(labels.values())
    frame = curves.assign(way=curves["order"].map(labels))
    color = alt.Color("way:N", sort=order, scale=alt.Scale(domain=order, range=[TEAL, BLUE, "#8a7a3c", RUST]),
                      legend=alt.Legend(title=None, orient="top", columns=2, labelLimit=260, symbolStrokeWidth=3))
    base = alt.Chart(frame).encode(
        x=alt.X("calls:Q", title="Calls made", axis=alt.Axis(format=",d", tickCount=6)),
        y=alt.Y("share_unpaid:Q", title="Unpaid balance reached", axis=alt.Axis(format=".0%", tickCount=5),
                scale=alt.Scale(domain=[0, 1])),
        color=color,
    )
    lines = base.mark_line().encode(
        strokeWidth=alt.condition(alt.datum.way == order[0], alt.value(3.5), alt.value(2)),
    )
    chosen = frame[frame["calls"] == calls]
    points = base.transform_filter(alt.datum.calls == calls).mark_point(filled=True, size=80, opacity=1).encode(
        tooltip=[
            alt.Tooltip("way:N", title="Order"),
            alt.Tooltip("calls:Q", title="Calls", format=","),
            alt.Tooltip("share_unpaid:Q", title="Unpaid balance reached", format=".1%"),
            alt.Tooltip("defaults_reached:Q", title="Defaulters reached", format=","),
        ],
    )
    marker = alt.Chart(chosen.head(1)).mark_rule(color=MUTED, strokeDash=[4, 4]).encode(x="calls:Q")
    return format_chart((marker + lines + points).properties(height=330))
