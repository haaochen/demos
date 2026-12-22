"""Overview: certified KPIs, active users with a brush-driven breakdown, north star.

The page draws every card frame and skeleton first; parallel fragments fill
them as their data arrives. The active users chart and its breakdown share one
fragment because the brush on one filters the other.
"""

from datetime import timedelta
from typing import Literal

import pandas as pd
import streamlit as st

import charts
import data
from components import card_menu, theme

KPI_HEIGHT = 178
CHART_HEIGHT = 330
NORTH_STAR_HEIGHT = 250
VERIFIED = ":green[:material/verified:]"

filters = data.current_filters()
st.session_state.setdefault("smooth", True)


def _pct_change(now: float, before: float) -> str | None:
    return f"{now / before - 1:+.1%}" if before else None


@st.fragment(parallel=True)
def kpi_row(f: data.Filters) -> None:
    usage = data.load_usage()
    daily = data.daily_totals(usage, f, f.start, f.end)
    previous = data.daily_totals(
        usage, f, f.start - timedelta(days=f.days), f.start - timedelta(days=1)
    )
    # A week of lead-in keeps the first 7-day average full.
    lead = data.daily_totals(usage, f, f.start - timedelta(days=6), f.end)
    trailing = lead.set_index("date").rolling(7, min_periods=1).mean().loc[pd.Timestamp(f.start) :]
    first, last = trailing.iloc[0], trailing.iloc[-1]
    stickiness = trailing["dau"] / trailing["mau"]
    signups_now = daily["signups"].sum()
    signups_before = previous["signups"].sum()
    weekly = daily.set_index("date").resample("W-SUN")

    kpis: list[tuple[str, str, str | None, str, pd.Series, Literal["line", "bar", "area"], str]] = [
        (
            f"Daily active users {VERIFIED}",
            charts.compact(last["dau"]),
            _pct_change(last["dau"], first["dau"]),
            "7-day average at the end of the range",
            trailing["dau"],
            "area",
            ":material/person:",
        ),
        (
            f"Weekly active users {VERIFIED}",
            charts.compact(daily["wau"].iloc[-1]),
            _pct_change(daily["wau"].iloc[-1], daily["wau"].iloc[0]),
            "Distinct users in the last 7 days",
            weekly["wau"].last(),
            "line",
            ":material/date_range:",
        ),
        (
            "Monthly active users",
            charts.compact(daily["mau"].iloc[-1]),
            _pct_change(daily["mau"].iloc[-1], daily["mau"].iloc[0]),
            "Distinct users in the last 30 days",
            weekly["mau"].last(),
            "line",
            ":material/calendar_month:",
        ),
        (
            "Stickiness",
            f"{stickiness.iloc[-1]:.1%}",
            f"{(stickiness.iloc[-1] - stickiness.iloc[0]) * 100:+.1f} pts",
            "DAU divided by MAU",
            stickiness,
            "line",
            ":material/repeat:",
        ),
        (
            "New signups",
            charts.compact(signups_now),
            _pct_change(signups_now, signups_before),
            "Total in the range, compared with the previous period",
            weekly["signups"].sum(),
            "bar",
            ":material/person_add:",
        ),
    ]
    # A grid keeps equal widths. Each tile needs about 205px before its label and
    # delta description are cut off, so the grid wraps rather than truncating.
    with st.grid(5, gap="small", min_column_width=205):
        for label, value, delta, help_text, trend, chart_type, icon in kpis:
            st.metric(
                label,
                value,
                delta,
                delta_description="vs. previous period"
                if "signups" in label
                else "vs. start of range",
                help=help_text,
                icon=icon,
                chart_data=trend.round(3),
                chart_type=chart_type,
                border=True,
                height=KPI_HEIGHT,
            )


@st.fragment(parallel=True)
def activity(f: data.Filters) -> None:
    """Active users with a brush; the brushed range drives the breakdown card."""
    usage = data.load_usage()
    wide = data.active_by_platform(usage, f, smooth=st.session_state.smooth)
    chart_col, side_col = st.columns([5, 3])
    with chart_col.card(
        f"Active users {VERIFIED}",
        icon=":material/stacked_line_chart:",
        caption="Stacked by platform. Pick the brush in the chart toolbar and drag to focus a range.",
    ) as card:
        card_menu(card.header_extras, "active_users", {"smooth": "7-day average"})
        event = st.echarts_chart(
            charts.active_users(wide, theme()),
            on_select="rerun",
            key="active_brush",
            height=CHART_HEIGHT,
            alt="Daily active users by platform, growing since the onboarding redesign",
        )
    picked = charts.brushed_range(event, wide)
    start, end = picked or (f.start, f.end)
    by_plan = data.breakdown(usage, f, start, end)
    per_platform = by_plan.drop(columns="plan").sum()
    total = float(per_platform.sum())
    mobile = float(per_platform.reindex(["iOS", "Android"]).fillna(0).sum())
    paid = float(by_plan[by_plan["plan"] != "Free"].drop(columns="plan").sum().sum())
    with side_col.card(
        "Who's active",
        icon=":material/donut_small:",
        caption=f"Average DAU, {start:%b %-d} – {end:%b %-d}",
    ) as card:
        if picked:
            card.header_extras.badge(
                "Brushed range", icon=":material/ink_selection:", color="primary"
            )
        st.echarts_chart(
            charts.breakdown(by_plan, theme()),
            height=CHART_HEIGHT - 112,
            alt=f"Free users make up most daily active users between {start:%b %-d} and {end:%b %-d}",
        )
        with st.container(horizontal=True, gap="small"):
            st.metric("Avg DAU", charts.compact(total), border=True)
            st.metric("Mobile share", f"{mobile / total:.0%}" if total else "—", border=True)
            st.metric("Paid share", f"{paid / total:.0%}" if total else "—", border=True)


@st.fragment(parallel=True)
def north_star(f: data.Filters) -> None:
    usage = data.load_usage()
    weekly = data.weekly_collab(usage, f)
    latest, prior = weekly["collab_docs"].iloc[-1], weekly["collab_docs"].iloc[-5]
    goal = round(weekly["collab_docs"].max() * 1.08, -2)
    value_col, chart_col = st.columns([1, 3], vertical_alignment="center")
    with value_col:
        st.metric(
            "Last full week",
            charts.compact(latest),
            f"{latest / prior - 1:+.1%}",
            delta_description="vs. 4 weeks earlier",
        )
        st.progress(
            min(latest / goal, 1.0),
            text=f"{latest / goal:.0%} of the Q4 goal ({charts.compact(goal)})",
        )
    with chart_col:
        st.echarts_chart(
            charts.north_star(weekly, goal),
            height=NORTH_STAR_HEIGHT,
            alt="Weekly collaborative docs climbing toward the Q4 goal",
        )


@st.fragment(parallel=True)
def signups_by_country(f: data.Filters) -> None:
    usage = data.load_usage()
    rows = data.segment(usage, f)
    rows = rows[(rows["date"] >= pd.Timestamp(f.start)) & (rows["date"] <= pd.Timestamp(f.end))]
    by_country = rows.groupby("country")["signups"].sum().sort_values(ascending=False).reset_index()
    st.echarts_chart(
        charts.signups_by_country(by_country),
        height=NORTH_STAR_HEIGHT,
        alt=f"Most new signups come from {by_country.iloc[0].country}",
    )


# =============================================================================
# Layout
# =============================================================================

with st.skeleton(height=KPI_HEIGHT):
    kpi_row(filters)

with st.skeleton(height=CHART_HEIGHT + 96):
    activity(filters)

star_col, country_col = st.columns([2, 1])
with star_col.card(
    f"North star: weekly collaborative docs {VERIFIED}",
    icon=":material/star:",
    caption="Docs that two or more people edited in the same week, last 6 months",
) as card:
    card_menu(card.header_extras, "north_star")
    with st.skeleton(height=NORTH_STAR_HEIGHT):
        north_star(filters)
with (
    country_col.card(
        "New signups by country",
        icon=":material/public:",
        caption="Total in the selected range",
    ),
    st.skeleton(height=NORTH_STAR_HEIGHT),
):
    signups_by_country(filters)
