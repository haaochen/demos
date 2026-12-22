"""Retention: a weekly cohort triangle and retention curves.

Clicking a heatmap cell selects its cohort: the row gets a frame and its curve
is highlighted against the other cohorts. Both cards live in one fragment, so
a click or the %/users toggle reruns only this section.
"""

from datetime import timedelta

import pandas as pd
import streamlit as st

import charts
import data
from components import card_menu, theme

HEATMAP_HEIGHT = 470
KPI_HEIGHT = 128

filters = data.current_filters()


def cohorts_in_range(f: data.Filters) -> pd.DataFrame:
    table = data.cohort_table(data.load_retention(), f)
    cohort = pd.to_datetime(table["cohort"]).dt.date
    in_range = (cohort >= f.start - timedelta(days=6)) & (cohort <= f.end)
    return table[in_range]


def retention_at(table: pd.DataFrame, week: int, *, redesigned: bool | None = None) -> float | None:
    rows = table[table["week"] == week]
    if redesigned is not None:
        after = pd.to_datetime(rows["cohort"]).dt.date >= data.REDESIGN
        rows = rows[after if redesigned else ~after]
    return float(rows["users"].sum() / rows["size"].sum()) if rows["size"].sum() else None


def kpis(table: pd.DataFrame) -> None:
    with st.container(horizontal=True, gap="small"):
        for week in (1, 4, 8):
            overall = retention_at(table, week)
            after = retention_at(table, week, redesigned=True)
            before = retention_at(table, week, redesigned=False)
            delta = (
                f"{(after - before) * 100:+.1f} pts"
                if after is not None and before is not None
                else None
            )
            st.metric(
                f"Week {week} retention",
                f"{overall:.1%}" if overall is not None else "—",
                delta,
                delta_description="redesign cohorts vs. earlier"
                if delta
                else "not enough cohorts yet",
                icon=":material/autorenew:",
                border=True,
                height=KPI_HEIGHT,
                help=f"Share of each cohort still active {week} weeks after signup, across cohorts that reached week {week}.",
            )
        sizes = table[table["week"] == 0]
        st.metric(
            "Users in cohorts",
            charts.compact(sizes["size"].sum()),
            f"{len(sizes)} cohorts",
            delta_color="off",
            delta_arrow="off",
            icon=":material/groups:",
            border=True,
            height=KPI_HEIGHT,
        )


@st.fragment
def cohorts(table: pd.DataFrame) -> None:
    heat_col, curve_col = st.columns([3, 2])
    with heat_col.card(
        "Cohort retention :green-badge[:material/verified:]",
        icon=":material/grid_on:",
        caption="Weekly signup cohorts. Click a cell to highlight its cohort.",
    ) as card:
        show_users = (
            card.header_extras.segmented_control(
                "Show",
                ["%", "Users"],
                default="%",
                required=True,
                key="retention_unit",
                label_visibility="collapsed",
            )
            == "Users"
        )
        card_menu(card.header_extras, "retention")
        event = st.session_state.get("cohort_heatmap")
        picked = [
            i
            for group in (event.selection.selected if event else [])
            for i in group["data_indices"]
        ]
        ordered = table.reset_index(drop=True)
        selected = (
            ordered.loc[picked[0], "cohort_label"] if picked and picked[0] < len(ordered) else None
        )
        st.echarts_chart(
            charts.cohort_heatmap(ordered, show_users=show_users),
            on_select="rerun",
            key="cohort_heatmap",
            height=HEATMAP_HEIGHT,
            alt="Weekly cohort retention; cohorts after the onboarding redesign keep more users",
        )
    with curve_col.card(
        "Retention curves",
        icon=":material/ssid_chart:",
        caption=f"Cohort of {selected} vs. the average"
        if selected
        else "Each cohort in gray, the average in color",
    ) as card:
        if selected:
            card.header_extras.badge(selected, icon=":material/ads_click:", color="primary")
        st.echarts_chart(
            charts.retention_curves(
                ordered,
                selected=selected,
                show_users=show_users,
                theme=theme(),
            ),
            height=HEATMAP_HEIGHT - 4,
            alt=f"Retention curve of the {selected} cohort against the average"
            if selected
            else "Retention flattens after week 4 for every cohort",
        )


with st.skeleton(height=KPI_HEIGHT):
    table = cohorts_in_range(filters)
    if table.empty:
        st.info(
            "No signup cohort started in this range. Pick a longer range to see retention.",
            icon=":material/date_range:",
        )
        st.stop()
    kpis(table)

with st.skeleton(height=HEATMAP_HEIGHT + 96):
    cohorts(table)
