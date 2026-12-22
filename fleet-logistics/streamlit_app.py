"""Atlas control tower: a map-first logistics dashboard for a European freight network.

Demonstrates:
- A filter toolbar bound to the URL: a pickup date range with quick-select
  presets, carrier pills, and a status/mode popover, plus a reset callback
- A pydeck network map (lanes as arcs, hubs as dots or 3D columns) whose
  selection cross-filters every card. The selected hub or lane shows as a
  removable chip and is mirrored into the URL so the view can be shared.
- Layout-first loading: the main script draws every card frame and skeleton
  first; independent cards load in ``@st.fragment(parallel=True)``, and the
  map fills a reserved slot at the end of the run
- An ECharts sankey (hub → carrier → status) whose clicks filter the
  exceptions table in the same fragment
- An exceptions table with progress, badge, and datetime columns, and a
  ``ButtonColumn`` that opens a shipment journey drawer

All data is synthetic. Replace ``data.load_shipments`` with your own query.
"""

from __future__ import annotations

from datetime import date, timedelta

import pandas as pd
import streamlit as st

import charts
import components
import data

st.set_page_config(
    page_title="Atlas control tower",
    page_icon=":material/local_shipping:",
    layout="wide",
)

# Skeleton heights match the content that replaces them, so nothing moves when
# the data arrives.
KPI_HEIGHT = 164
# Matches the rail's two cards. height="stretch" fills the row on desktop
# but collapses to 100px once the columns stack on a phone.
MAP_HEIGHT = 587
RAIL_TABLE_HEIGHT = 278  # Header + 8 rows
LANES_TABLE_HEIGHT = 217  # Header + 6 rows
# Sankey card + gap + exceptions card; a card header with caption adds 78px.
FLOW_ROW_HEIGHT = charts.FLOW_HEIGHT + 78 + 16 + charts.TABLE_HEIGHT + 78

TODAY = date.today()
NOW = data.snapshot_time(TODAY)
DEFAULT_DATES = (TODAY - timedelta(days=29), TODAY)
QUICK_RANGES = {
    "Today": (TODAY, TODAY),
    "Last 7 days": (TODAY - timedelta(days=6), TODAY),
    "Last 14 days": (TODAY - timedelta(days=13), TODAY),
    "Last 30 days": DEFAULT_DATES,
    "This month": (TODAY.replace(day=1), TODAY),
}


# =============================================================================
# Map selection → page scope
# =============================================================================

st.session_state.setdefault("map_version", 0)
st.session_state.setdefault("flow_version", 0)
if "scope" not in st.session_state:
    # A shared link carries the scope in the URL.
    hub, to = st.query_params.get("hub"), st.query_params.get("to")
    st.session_state.scope = (
        data.Scope(hub, to if to in data.DESTINATIONS else None)
        if hub in data.HUBS
        else None
    )


def map_key() -> str:
    # A new key remounts the map, which is the only way to clear its selection.
    return f"network_map_{st.session_state.map_version}"


def set_scope(scope: data.Scope | None) -> None:
    st.session_state.scope = scope
    if scope:
        st.query_params["hub"] = scope.hub
        if scope.destination:
            st.query_params["to"] = scope.destination
        else:
            st.query_params.pop("to", None)
    else:
        st.query_params.pop("hub", None)
        st.query_params.pop("to", None)


def on_map_select() -> None:
    objects = st.session_state[map_key()].selection.objects
    hubs = objects.get("hubs") or objects.get("hub_columns")
    lanes = objects.get("lanes")
    if hubs:
        set_scope(data.Scope(hubs[0]["hub"]))
    elif lanes:
        set_scope(data.Scope(lanes[0]["hub"], lanes[0]["destination"]))
    else:
        set_scope(None)
    # Streamlit fades every unselected object on every layer while a selection
    # is active, which would also fade the selected hub's own lanes. Remount the
    # map without a selection; network_map highlights the scope itself.
    st.session_state.map_version += 1


def clear_flow() -> None:
    st.session_state.flow_version += 1


def clear_scope() -> None:
    set_scope(None)
    st.session_state.map_version += 1


def reset_filters() -> None:
    # Assigning keys resets bound widgets and their URL parameters.
    st.session_state.dates = DEFAULT_DATES
    st.session_state.carriers = []
    st.session_state.statuses = []
    st.session_state.modes = []
    clear_scope()


def min_lane_volume(filters: data.Filters) -> int:
    """Shipments a lane needs in the period before its on-time rate counts."""
    return 20 if filters.days >= 14 else 5


def current_filters() -> data.Filters:
    dates = st.session_state.dates or DEFAULT_DATES
    start = dates[0]
    end = dates[1] if len(dates) > 1 else dates[0]  # A range in progress
    return data.Filters(
        start=start,
        end=end,
        carriers=tuple(st.session_state.carriers or ()),
        statuses=tuple(st.session_state.statuses or ()),
        modes=tuple(st.session_state.modes or ()),
        scope=st.session_state.scope,
    )


# =============================================================================
# Cards (each loads in its own parallel fragment)
# =============================================================================


@st.fragment(parallel=True)
def kpi_strip(filters: data.Filters) -> None:
    shipments = data.load_shipments(TODAY)
    unscoped_dates = data.apply_filters(shipments, filters, dates=False)
    scoped = data.apply_filters(shipments, filters)
    daily = data.daily_kpis(unscoped_dates, filters.start, filters.end)

    prev_end = filters.start - timedelta(days=1)
    prev_start = prev_end - timedelta(days=filters.days - 1)
    previous = data.apply_filters(
        shipments,
        data.Filters(
            prev_start,
            prev_end,
            filters.carriers,
            filters.statuses,
            filters.modes,
            filters.scope,
        ),
    )
    has_previous = prev_start >= TODAY - timedelta(days=data.HISTORY_DAYS - 1)
    on_time = data.on_time_rate(scoped)
    on_time_prev = data.on_time_rate(previous) if has_previous else None
    delivered = scoped[scoped["delivered"].notna()]
    transit = delivered["transit_h"].mean() if len(delivered) else None
    transit_prev = (
        previous.loc[previous["delivered"].notna(), "transit_h"].mean()
        if has_previous and len(previous)
        else None
    )
    on_road = data.open_at(unscoped_dates, NOW)
    week_ago = data.open_at(unscoped_dates, NOW - timedelta(days=7))
    delayed = int((on_road["promised"] < NOW).sum())
    delayed_week_ago = int((week_ago["promised"] < NOW - timedelta(days=7)).sum())
    vs_previous = f"vs. previous {filters.days} days"

    with st.container(horizontal=True):
        st.metric(
            "On-time delivery",
            charts.pct(on_time),
            None
            if on_time is None or on_time_prev is None
            else f"{(on_time - on_time_prev) * 100:+.1f} pts",
            delta_description=vs_previous,
            chart_data=daily["on_time"].fillna(0),
            chart_type="area",
            icon=":material/verified:",
            help=f"Delivered by the promised time. Target: {data.ON_TIME_TARGET:.0%}.",
            border=True,
            height=KPI_HEIGHT,
        )
        st.metric(
            "In transit now",
            f"{len(on_road):,}",
            f"{len(on_road) - len(week_ago):+,}",
            delta_color="off",
            delta_description="vs. 7 days ago",
            chart_data=daily["in_transit"],
            chart_type="bar",
            icon=":material/local_shipping:",
            help=f"Picked up and not yet delivered at {NOW:%H:%M} today.",
            border=True,
            height=KPI_HEIGHT,
        )
        st.metric(
            "Delayed now",
            f"{delayed:,}",
            f"{delayed - delayed_week_ago:+,}",
            delta_color="inverse",
            delta_description="vs. 7 days ago",
            chart_data=daily["delayed"],
            chart_type="bar",
            icon=":material/warning:",
            help="In transit and already past the promised delivery time.",
            border=True,
            height=KPI_HEIGHT,
        )
        st.metric(
            "Avg. transit time",
            "—" if transit is None or pd.isna(transit) else f"{transit:.1f} h",
            None
            if transit is None or transit_prev is None or pd.isna(transit_prev)
            else f"{transit - transit_prev:+.1f} h",
            delta_color="inverse",
            delta_description=vs_previous,
            chart_data=daily["transit_h"].ffill().fillna(0),
            chart_type="line",
            icon=":material/timer:",
            help="Pickup to delivery, for shipments delivered in the period.",
            border=True,
            height=KPI_HEIGHT,
        )


@st.fragment(parallel=True)
def hub_body(filters: data.Filters) -> None:
    shipments = data.load_shipments(TODAY)
    if filters.scope is None:
        hubs = data.hub_table(data.apply_filters(shipments, filters))
        hubs["on_time"] *= 100
        st.dataframe(
            hubs[["hub", "shipments", "on_time"]],
            column_config={
                "hub": st.column_config.TextColumn("Hub", width="small"),
                "shipments": st.column_config.NumberColumn(
                    "Volume", format="%,d", width="small"
                ),
                "on_time": st.column_config.ProgressColumn(
                    "On time", format="%.1f%%", min_value=0, max_value=100
                ),
            },
            hide_index=True,
            height=RAIL_TABLE_HEIGHT,
            key="hub_table",
            alt="Shipments and on-time rate per hub",
        )
        return

    scoped = data.apply_filters(shipments, filters)
    daily = data.daily_kpis(scoped, filters.start, filters.end)
    on_road = data.open_at(scoped, NOW)
    with st.container(height=RAIL_TABLE_HEIGHT, border=False, gap="small"):
        st.echarts_chart(
            charts.daily_volume(daily),
            height=150,
            alt=f"Daily pickups for {filters.scope.label()}",
        )
        with st.container(horizontal=True, gap="small"):
            st.metric("Shipments", f"{len(scoped):,}", border=True)
            st.metric("On time", charts.pct(data.on_time_rate(scoped)), border=True)
            st.metric(
                "Delayed now",
                f"{int((on_road['promised'] < NOW).sum()):,}",
                border=True,
            )


@st.fragment(parallel=True)
def lanes_body(filters: data.Filters, ranking: str) -> None:
    shipments = data.load_shipments(TODAY)
    lane_filters = filters
    if filters.scope and filters.scope.destination:
        # A selected lane still lists its hub's other lanes for comparison.
        lane_filters = data.Filters(
            filters.start,
            filters.end,
            filters.carriers,
            filters.statuses,
            filters.modes,
            data.Scope(filters.scope.hub),
        )
    lanes = data.lane_table(data.apply_filters(shipments, lane_filters))
    if ranking == "Busiest":
        lanes = lanes[lanes["shipments"] > 0].nlargest(6, "shipments")
    else:
        lanes = lanes[lanes["shipments"] >= min_lane_volume(filters)].nsmallest(
            6, "on_time"
        )
    lanes["lane"] = lanes["hub"] + " → " + lanes["destination"]
    lanes["on_time"] *= 100
    st.dataframe(
        lanes[["lane", "shipments", "on_time"]],
        column_config={
            "lane": st.column_config.TextColumn("Lane"),
            "shipments": st.column_config.NumberColumn(
                "Volume", format="%,d", width="small"
            ),
            "on_time": st.column_config.ProgressColumn(
                "On time", format="%.1f%%", min_value=0, max_value=100, width="small"
            ),
        },
        hide_index=True,
        height=LANES_TABLE_HEIGHT,
        key="lane_table",
        alt="Busiest lanes by volume with on-time rate",
    )


@st.fragment(parallel=True)
def on_time_card(filters: data.Filters) -> None:
    """Draws its own card, because its window control reruns only this card."""
    with st.card(
        "On-time rate by carrier",
        icon=":material/show_chart:",
        caption="Share delivered by the promised time, by pickup day",
    ) as card:
        window = card.header_extras.segmented_control(
            "Smoothing",
            ["7-day", "Daily"],
            default="7-day",
            required=True,
            key="trend_window",
            label_visibility="collapsed",
        )
        with st.skeleton(height=charts.CHART_HEIGHT):
            shipments = data.load_shipments(TODAY)
            scoped = data.apply_filters(shipments, filters)
            delivered = scoped[scoped["delivered"].notna()].assign(
                day=lambda d: d["picked_up"].dt.normalize(),
                on_time=lambda d: d["status"] == "On time",
            )
            daily = (
                delivered.pivot_table(
                    index="day", columns="carrier", values="on_time", aggfunc="mean"
                )
                .reindex(pd.date_range(filters.start, filters.end, freq="D"))
                .rename_axis("day")
            )
            if window == "7-day":
                daily = daily.rolling(7, min_periods=3).mean()
            carriers = [c for c in data.CARRIERS if c in daily.columns]
            st.echarts_chart(
                charts.on_time_trend(daily.reset_index(), carriers),
                height=charts.CHART_HEIGHT,
                key="on_time_trend",
                alt="On-time rate per carrier over time against the 90% target",
            )


@st.fragment(parallel=True)
def promise_body(filters: data.Filters) -> None:
    scoped = data.apply_filters(data.load_shipments(TODAY), filters)
    delivered = scoped[scoped["delivered"].notna()]
    late_share = (delivered["delay_h"] > 0).mean() if len(delivered) else 0
    st.echarts_chart(
        charts.promise_histogram(delivered),
        height=charts.CHART_HEIGHT,
        key="promise_histogram",
        alt=f"Delivery time against the promise: {late_share:.0%} arrived late",
    )


@st.fragment(parallel=True)
def flow_and_exceptions(filters: data.Filters) -> None:
    """Sankey and exceptions share a fragment: a sankey click filters the table."""
    shipments = data.load_shipments(TODAY)
    scoped = data.apply_filters(shipments, filters)
    with st.card(
        "Shipment flow",
        icon=":material/account_tree:",
        caption="Hub → carrier → status. Click a node to filter the exceptions below.",
    ):
        option, nodes = charts.flow_sankey(scoped)
        event = st.echarts_chart(
            option,
            on_select="rerun",
            # A new key clears the selection: when the nodes change, or when
            # the filter chip is closed.
            key=f"flow_{st.session_state.flow_version}_"
            + ",".join(n["name"] for n in nodes),
            height=charts.FLOW_HEIGHT,
            alt="Shipment volume flowing from hubs through carriers to delivery status",
        )
    picked = [
        nodes[i]
        for group in event.selection.selected
        if group.get("data_type") == "node"
        for i in group["data_indices"]
    ]
    pick = picked[0] if picked else None

    exceptions = data.exceptions(scoped, NOW)
    if pick and pick["kind"] != "hub":
        exceptions = exceptions[exceptions[pick["kind"]] == pick["name"]]
    if pick and pick["kind"] == "hub":
        exceptions = exceptions[exceptions["hub"] == pick["name"]]
    total = len(exceptions)
    exceptions = exceptions.head(200).reset_index(drop=True)
    exceptions["status_badge"] = exceptions["status"].map(lambda s: [s])
    exceptions["journey"] = ":material/route: Journey"
    exceptions["trip"] = exceptions["progress"] * 100

    with st.card(
        "Exceptions",
        icon=":material/report:",
        caption=f"{total:,} late or delayed shipments, worst first",
    ) as card:
        if pick:
            card.header_extras.button(
                pick["name"],
                icon=":material/close:",
                icon_position="right",
                type="primary",
                key="clear_flow",
                help="Clear the flow filter",
                on_click=clear_flow,
            )
        card.header_extras.download_button(
            "",
            exceptions.drop(columns=["journey", "status_badge"]).to_csv(index=False),
            file_name="atlas-exceptions.csv",
            mime="text/csv",
            icon=":material/download:",
            help="Download as CSV",
            on_click="ignore",
        )
        st.dataframe(
            exceptions,
            column_order=[
                "shipment_id",
                "journey",
                "status_badge",
                "lane",
                "carrier",
                "customer",
                "issues",
                "trip",
                "delay_h",
                "promised",
                "eta",
            ],
            column_config={
                "shipment_id": st.column_config.TextColumn(
                    "Shipment", pinned=True, width="small"
                ),
                "lane": st.column_config.TextColumn("Lane"),
                "carrier": st.column_config.TextColumn("Carrier", width="small"),
                "status_badge": st.column_config.MultiselectColumn(
                    "Status",
                    options=data.EXCEPTION_STATUSES,
                    color=["orange", "red"],
                ),
                "issues": st.column_config.MultiselectColumn(
                    "Issues", options=data.ISSUES, color="auto"
                ),
                "trip": st.column_config.ProgressColumn(
                    "Trip",
                    format="%.0f%%",
                    min_value=0,
                    max_value=100,
                    width="small",
                    help="Share of the expected transit time already driven",
                ),
                "delay_h": st.column_config.NumberColumn(
                    "Behind",
                    format="%.1f h",
                    width="small",
                    help="Hours past the promised delivery time",
                ),
                "customer": st.column_config.TextColumn("Customer"),
                "promised": st.column_config.DatetimeColumn(
                    "Promised", format="ddd MMM D, HH:mm"
                ),
                "eta": st.column_config.DatetimeColumn(
                    "ETA / arrived", format="ddd MMM D, HH:mm"
                ),
                "journey": st.column_config.ButtonColumn(
                    "",
                    type="tertiary",
                    pinned=True,
                    width="small",
                    key="journey_click",
                    on_click=lambda: components.journey_drawer(
                        exceptions.iloc[st.session_state.journey_click.row], NOW
                    ),
                ),
            },
            hide_index=True,
            height=charts.TABLE_HEIGHT,
            key="exceptions_table",
            alt="Late and delayed shipments with their trip progress and issues",
        )


# =============================================================================
# Page
# =============================================================================

with st.container(horizontal=True, vertical_alignment="center"):
    with st.container(gap=None):
        st.title("Atlas control tower", icon=":material/local_shipping:", anchor=False)
        summary = st.empty()
    st.badge(
        f"Snapshot {NOW:%a %H:%M}",
        icon=":material/schedule:",
        color="gray",
        help="All live counts are measured at this time.",
    )
    st.button(
        "Reset",
        icon=":material/restart_alt:",
        type="tertiary",
        key="reset",
        on_click=reset_filters,
    )

with st.container(horizontal=True, vertical_alignment="center", gap="small"):
    st.date_input(
        "Pickup dates",
        value=DEFAULT_DATES,
        min_value=TODAY - timedelta(days=data.HISTORY_DAYS - 1),
        max_value=TODAY,
        quick_select_options=QUICK_RANGES,
        format="MM/DD/YYYY",
        key="dates",
        bind="query-params",
        label_visibility="collapsed",
        width=230,
    )
    st.pills(
        "Carriers",
        data.CARRIERS,
        selection_mode="multi",
        key="carriers",
        bind="query-params",
        label_visibility="collapsed",
        size="large",
    )
    with st.popover("Filters", icon=":material/tune:"):
        st.pills(
            "Status",
            data.STATUSES,
            selection_mode="multi",
            key="statuses",
            bind="query-params",
            help="Leave empty to include every status.",
        )
        st.pills(
            "Mode",
            data.MODES,
            selection_mode="multi",
            key="modes",
            bind="query-params",
            format_func=data.MODE_LABELS.get,
        )
    if st.session_state.scope:
        st.button(
            st.session_state.scope.label(),
            icon=":material/close:",
            icon_position="right",
            type="primary",
            key="clear_scope",
            help="Clear the map selection",
            on_click=clear_scope,
        )

filters = current_filters()
summary.caption(filters.describe())

with st.skeleton(height=KPI_HEIGHT):
    kpi_strip(filters)

map_col, rail_col = st.columns([7, 3])
with map_col.card(
    "Network",
    icon=":material/map:",
    caption="Arc width shows volume; orange lanes run below 80% on time. "
    "Click a hub or lane to focus the page.",
) as map_card:
    view = map_card.header_extras.segmented_control(
        "Map view",
        ["2D", "3D"],
        default="2D",
        required=True,
        key="map_view",
        label_visibility="collapsed",
    )
    # The main script fills this slot last, after every other card is drawn.
    map_slot = st.container()

with rail_col:
    scope = filters.scope
    with st.card(
        f"{scope.label()}" if scope else "Hubs",
        icon=":material/warehouse:",
        caption="Daily pickups and live counts" if scope else "Volume and on-time rate",
    ) as hub_card:
        if scope:
            hub_card.header_extras.badge("Focused", icon=":material/my_location:")
        with st.skeleton(height=RAIL_TABLE_HEIGHT):
            hub_body(filters)
    ranking = st.session_state.get("lane_ranking", "Busiest")
    with st.card(
        f"{scope.hub} lanes" if scope else "Lanes",
        icon=":material/alt_route:",
        caption="Top six by volume"
        if ranking == "Busiest"
        else f"Lowest on-time rate, {min_lane_volume(filters)}+ shipments",
    ) as lanes_card:
        lanes_card.header_extras.segmented_control(
            "Lane ranking",
            ["Busiest", "At risk"],
            default="Busiest",
            required=True,
            key="lane_ranking",
            label_visibility="collapsed",
        )
        with st.skeleton(height=LANES_TABLE_HEIGHT):
            lanes_body(filters, ranking)

trend_col, promise_col = st.columns([3, 2])
with trend_col:
    on_time_card(filters)
with promise_col.card(
    "Delivery vs. promise",
    icon=":material/hourglass_bottom:",
    caption="Delivered shipments by hours early or late",
):
    with st.skeleton(height=charts.CHART_HEIGHT):
        promise_body(filters)

with st.skeleton(height=FLOW_ROW_HEIGHT):
    flow_and_exceptions(filters)

with map_slot.skeleton(height=MAP_HEIGHT):
    shipments = data.load_shipments(TODAY)
    network = data.apply_filters(shipments, filters, scope=False)
    st.pydeck_chart(
        charts.network_map(
            data.hub_table(network),
            data.lane_table(network),
            filters.scope,
            three_d=view == "3D",
        ),
        height=MAP_HEIGHT,
        on_select=on_map_select,
        selection_mode="single-object",
        key=map_key(),
        alt="Freight network map: eight hubs and their lanes across Europe",
    )
