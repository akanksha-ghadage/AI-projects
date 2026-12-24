"""Calculations shared by the portfolio filters and the SQL workbench."""

from .settings import DELAY_BANDS, LIMIT_BANDS

GROUPS = {"Overall": None, "Credit limit": "limit_band", "Delayed months": "delay_band"}
ALL_LIMITS = "All credit limits"
ALL_DELAYS = "All delay bands"


def select_cohorts(frame, limit_band=ALL_LIMITS, delay_band=ALL_DELAYS):
    mask = frame["accounts"].notna()
    if limit_band != ALL_LIMITS:
        mask &= frame["limit_band"].eq(limit_band)
    if delay_band != ALL_DELAYS:
        mask &= frame["delay_band"].eq(delay_band)
    return frame.loc[mask]


def cohort_totals(frame):
    accounts = int(frame["accounts"].sum())
    defaults = int(frame["defaults"].sum())
    return accounts, defaults, defaults / accounts if accounts else 0.0


def review_totals(scores, review_percent):
    reviewed = scores.loc[scores["decile"] <= review_percent // 10]
    accounts, defaults, rate = cohort_totals(reviewed)
    all_defaults = int(scores["defaults"].sum())
    return accounts, defaults, rate, defaults / all_defaults if all_defaults else 0.0


def cohort_sql(group, limit_band=ALL_LIMITS, delay_band=ALL_DELAYS):
    """Build a weighted aggregate query from the known cohort dimensions."""
    column = GROUPS[group]
    filters = []
    for field, selected, sentinel, choices in (
        ("limit_band", limit_band, ALL_LIMITS, LIMIT_BANDS),
        ("delay_band", delay_band, ALL_DELAYS, DELAY_BANDS),
    ):
        if selected == sentinel:
            continue
        if selected not in choices:
            raise ValueError(f"Unknown {field}: {selected}")
        filters.append(f"{field} = '{selected}'")
    columns = [column] if column else []
    columns += [
        "SUM(accounts)::BIGINT AS accounts",
        "SUM(defaults)::BIGINT AS defaults",
        "SUM(defaults)::DOUBLE / NULLIF(SUM(accounts), 0) AS default_rate",
    ]
    query = "SELECT\n    " + ",\n    ".join(columns) + "\nFROM demo.limit_delay"
    if filters:
        query += "\nWHERE " + "\n  AND ".join(filters)
    if column:
        query += f"\nGROUP BY {column}\nORDER BY default_rate DESC, {column}"
    return query


CALL_ORDERS = {
    "risk_x_balance": "Risk × balance",
    "late_then_balance": "Late, by balance",
    "balance": "Biggest balance",
    "risk": "Riskiest first",
}


def calls_worth_making(curves, cost, saved):
    """Stop when the next customer's expected saving falls below the cost of calling them.

    The stopping point uses predictions only. The outcomes are used afterwards to score it.
    """
    ranked = curves[curves["order"] == "risk_x_balance"].sort_values("calls")
    below = ranked[ranked["next_expected"] * saved < cost]
    row = below.iloc[0]
    calls = int(row["calls"])
    risk = curves[(curves["order"] == "risk") & (curves["calls"] == calls)].iloc[0]
    return {
        "calls": calls,
        "net": float(row["unpaid_reached"] * saved - calls * cost),
        "net_risk_order": float(risk["unpaid_reached"] * saved - calls * cost),
    }
