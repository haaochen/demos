"""Features: insight tiles, an adoption vs. engagement map, recent launches,
and a feature table.

The page draws every frame and skeleton first; the cards load in parallel
fragments. Clicking a bubble, or a row's Details button, opens the feature
dialog.
"""

import pandas as pd
import streamlit as st

import charts
import data
from components import card_menu, feature_dialog, theme

INSIGHT_HEIGHT = 168
TILE_MIN_WIDTH = 275
MAP_HEIGHT = 440
LAUNCHES_HEIGHT = 150
AREAS_HEIGHT = 150
# The rendered height of the full table at this theme's font size.
TABLE_HEIGHT = 470

filters = data.current_filters()


def summary_for(f: data.Filters) -> pd.DataFrame:
    return data.feature_summary(data.load_feature_usage(), f)


@st.fragment(parallel=True)
def insights(f: data.Filters) -> None:
    summary = summary_for(f)
    grown = summary.dropna(subset=["change"])
    betas = summary[summary["status"] != "GA"]
    picks = [
        ("Most adopted", summary.loc[summary["adoption"].idxmax()], ":material/workspace_premium:"),
        ("Fastest growing", grown.loc[grown["change"].idxmax()], ":material/rocket_launch:"),
        ("Most engaging beta", betas.loc[betas["engagement"].idxmax()], ":material/bolt:"),
        ("Losing users", grown.loc[grown["change"].idxmin()], ":material/trending_down:"),
    ]
    # Two two-column grids in a two-column grid: the tiles go four across, then
    # two by two, then one per row, and never three plus one. Each tile needs
    # about 275px before "vs. 8 weeks ago" is cut off.
    with st.grid(2, gap="small", min_column_width=2 * TILE_MIN_WIDTH + 16):
        for pair in (picks[:2], picks[2:]):
            with st.grid(2, gap="small", min_column_width=TILE_MIN_WIDTH):
                for label, row, icon in pair:
                    change = row.change
                    st.metric(
                        label,
                        str(row.feature),
                        f"{change:+.0%} weekly users" if pd.notna(change) else "new",
                        delta_description="vs. 8 weeks ago",
                        icon=icon,
                        chart_data=row.trend,
                        chart_type="area",
                        border=True,
                        height=INSIGHT_HEIGHT,
                        help=f"{row.adoption:.0%} adoption · "
                        f"{row.engagement:.1f} uses per user per week",
                    )


def open_clicked_feature(summary: pd.DataFrame, f: data.Filters) -> None:
    event = st.session_state.feature_map
    for group in event.selection.selected:
        # Indices are positions among the rows of the series' area.
        rows = summary[summary["area"] == group["series_name"]]
        if group["data_indices"]:
            feature_dialog(rows.iloc[group["data_indices"][0]]["feature"], f)
            return


@st.fragment(parallel=True)
def feature_map(f: data.Filters) -> None:
    summary = summary_for(f)
    st.echarts_chart(
        charts.feature_map(summary, theme()),
        # Chart callbacks take no args, unlike widget callbacks.
        on_select=lambda: open_clicked_feature(summary, f),
        key="feature_map",
        height=MAP_HEIGHT,
        alt="Docs editor and comments are core habits; AI assist is growing fastest",
    )


@st.fragment(parallel=True)
def launches(f: data.Filters) -> None:
    recent = data.recent_launches(summary_for(f))
    on_track = int((recent["adoption"] >= recent["target"]).sum())
    st.echarts_chart(
        charts.recent_launches(recent, theme()),
        height=LAUNCHES_HEIGHT,
        alt=f"{on_track} of {len(recent)} recent launches have reached their adoption target",
    )
    with st.container(horizontal=True, gap="small"):
        reached = (recent["adoption"] >= recent["target"]).tolist()
        for feature, ok in zip(recent["feature"], reached, strict=True):
            st.badge(
                f"{feature}: {'on track' if ok else 'behind'}",
                icon=":material/check_circle:" if ok else ":material/schedule:",
                color="green" if ok else "orange",
            )


@st.fragment(parallel=True)
def areas(f: data.Filters) -> None:
    summary = summary_for(f)
    by_area = (
        summary.groupby("area")["uses"].sum().reindex(data.FEATURE_TAGS).fillna(0).reset_index()
    )
    by_area = by_area.sort_values("uses", ascending=False)
    st.echarts_chart(
        charts.uses_by_area(by_area),
        height=AREAS_HEIGHT,
        alt=f"{by_area.iloc[0].area} features get the most weekly uses",
    )


def open_feature_from_table(table: pd.DataFrame, f: data.Filters) -> None:
    feature_dialog(table.iloc[st.session_state.feature_click.row]["feature"], f)


@st.fragment(parallel=True)
def feature_table(f: data.Filters) -> None:
    table = summary_for(f).sort_values("users", ascending=False).reset_index(drop=True)
    table["details"] = ":material/open_in_new: Details"
    # The status column renders as a one-badge list.
    table["status"] = table["status"].map(lambda status: [status])
    st.dataframe(
        table,
        hide_index=True,
        height="content",
        placeholder="—",
        column_order=[
            "feature",
            "tags",
            "status",
            "launched",
            "adoption",
            "trend",
            "users",
            "change",
            "engagement",
            "details",
        ],
        column_config={
            "feature": st.column_config.TextColumn("Feature", pinned=True, width="medium"),
            "tags": st.column_config.MultiselectColumn(
                "Area", options=data.FEATURE_TAGS, color="auto"
            ),
            "status": st.column_config.MultiselectColumn(
                "Status",
                options=["GA", "Beta", "New"],
                color=["green", "orange", "violet"],
                width="small",
            ),
            "launched": st.column_config.DateColumn("Launched", format="MMM D, YYYY"),
            "adoption": st.column_config.ProgressColumn(
                "Adoption", format="percent", step=0.001, min_value=0, max_value=1
            ),
            "trend": st.column_config.LineChartColumn("Weekly users, 8 weeks", y_min=0),
            "users": st.column_config.NumberColumn("Weekly users", format="compact"),
            "change": st.column_config.NumberColumn(
                "8-week change", format="percent", step=0.001, help="New features have no baseline"
            ),
            "engagement": st.column_config.NumberColumn("Uses / user", format="%.1f"),
            "details": st.column_config.ButtonColumn(
                "Drill down",
                type="tertiary",
                key="feature_click",
                on_click=open_feature_from_table,
                args=(table, f),
            ),
        },
        alt="Features by weekly users with adoption, trend, and engagement",
    )


with st.skeleton(height=INSIGHT_HEIGHT):
    insights(filters)

map_col, side_col = st.columns([3, 2])
with map_col.card(
    "Adoption vs. engagement",
    icon=":material/bubble_chart:",
    caption="Bubble size is weekly users; lines mark the medians. Click a bubble for details.",
) as card:
    card_menu(card.header_extras, "features")
    with st.skeleton(height=MAP_HEIGHT):
        feature_map(filters)
with side_col:
    with st.card(
        "Recent launches",
        icon=":material/new_releases:",
        caption="Adoption against each launch's first-quarter target",
    ):
        with st.skeleton(height=LAUNCHES_HEIGHT):
            launches(filters)
    with st.card(
        "Uses by area",
        icon=":material/category:",
        caption="Weekly uses of each area's features",
    ):
        with st.skeleton(height=AREAS_HEIGHT):
            areas(filters)

with st.card("All features", icon=":material/view_list:", caption="Sorted by weekly users"):
    with st.skeleton(height=TABLE_HEIGHT):
        feature_table(filters)
