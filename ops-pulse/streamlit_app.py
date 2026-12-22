"""Pulse: a live service-health console for a payments platform.

Demonstrates:
- A locked dark mission-control theme set entirely in ``.streamlit/config.toml``
- A live bento (``st.grid`` with a pixel ``row_height`` and spanning cells) in a
  ``@st.fragment(run_every="2s")`` that a Live toggle pauses by redecorating
  the fragment without ``run_every``
- Streaming ECharts lines and areas, an SLO threshold, an error-budget gauge, a
  latency heatmap whose cells focus the page on a service, and incident lanes
- A services wall that refreshes every 10 seconds in its own parallel fragment
- An alerts table with severity, status, and tag badges, a budget-burn bar, and
  an Investigate button that opens an incident drawer with a runbook timeline
  and an Acknowledge action
- Filters bound to the URL and layout-first loading for the slow incident API

All data is synthetic and computed from the clock, so every viewer sees the
same numbers.
"""

from __future__ import annotations

import time
from datetime import UTC, datetime, timedelta

import streamlit as st

import charts
import data
from components import (
    alerts_columns,
    alerts_table,
    incident_drawer,
    incidents_with_state,
    on_call_drawer,
    status_badge,
)

st.set_page_config(
    page_title="Pulse · Service health",
    page_icon=":material/monitor_heart:",
    layout="wide",
)

ALL_REGIONS = "All regions"
ALL_SERVICES = "All services"
# The bento's pixel rows give every cell a definite height, which its
# height="stretch" charts and metrics fill.
ROW_HEIGHT = 156
HEATMAP_HEIGHT = 380
WALL_CARD_HEIGHT = 178


def table_height(rows: int) -> int:
    """The auto height of st.dataframe for ``rows`` rows, header included.

    Measured with this theme: rows are 31px at a 14px base font size.
    """
    return rows * 31 + 33


def reset_filters() -> None:
    st.session_state.region = ALL_REGIONS
    st.session_state.service = ALL_SERVICES
    st.session_state.window = data.DEFAULT_WINDOW


def set_live() -> None:
    # Freeze the clock where the user paused, so every chart shows that moment.
    st.session_state.paused_at = None if st.session_state.live else time.time()


def focus_from_heatmap() -> None:
    event = st.session_state.latency_heatmap
    rows = [i for group in event.selection.selected for i in group["data_indices"]]
    grid = st.session_state.heatmap_source
    st.session_state.service = grid.iloc[rows[0]]["service"] if rows else ALL_SERVICES


def focus_service(name: str) -> None:
    st.session_state.service = (
        ALL_SERVICES if st.session_state.service == name else name
    )


def clock() -> float:
    paused_at = st.session_state.get("paused_at")
    return paused_at if paused_at is not None else data.now()


def fmt_rps(value: float) -> str:
    return f"{value / 1000:.2f}k" if value >= 1000 else f"{value:,.0f}"


# =============================================================================
# Live bento
# =============================================================================


def live_bento(service: str | None, regions: tuple[str, ...], window: str) -> None:
    """KPI tiles and streaming charts. Redrawn every 2 seconds while live."""
    end = clock()
    series = data.region_series(service, regions, end, window)
    totals = data.totals(series, regions)
    current, first = totals.iloc[-1], totals.iloc[0]
    slo = data.BY_NAME[service].slo_p99 if service else data.PLATFORM_SLO_P99
    budget = data.error_budget(service)
    since = f"vs. {window} ago"
    trend = totals.iloc[-90:] if window == "15m" else totals.iloc[-60:]
    scope = service or "platform"

    # dense backfills the holes the spanning cards leave at three columns. The
    # tiles are independent, so their visual order may differ from the source.
    grid = st.grid(4, row_height=ROW_HEIGHT, gap="small", dense=True)
    with grid.cell(column_span=2, row_span=2):
        with st.card(
            "Throughput",
            icon=":material/speed:",
            caption=f"Requests/s by region · {scope}",
        ) as card:
            stamp = time.strftime("%H:%M:%S", time.gmtime(end))
            if st.session_state.get("paused_at") is None:
                card.header_extras.badge(
                    f"Live · {stamp}", icon=":material/sensors:", color="green"
                )
            else:
                card.header_extras.badge(
                    f"Paused · {stamp}", icon=":material/pause_circle:", color="gray"
                )
            st.echarts_chart(
                charts.throughput(series["rps"]),
                height="stretch",
                alt=f"Requests per second by region for the {scope}, "
                f"{fmt_rps(current['rps'])} now",
            )
    grid.metric(
        "Requests / s",
        fmt_rps(current["rps"]),
        f"{current['rps'] / first['rps'] - 1:+.1%}",
        delta_description=since,
        delta_color="off",
        chart_data=trend["rps"].round(0),
        chart_type="area",
        icon=":material/swap_vert:",
        border=True,
        height="stretch",
    )
    grid.metric(
        "p99 latency",
        f"{current['p99']:,.0f} ms",
        f"{round(current['p99'] - first['p99']) + 0:+,} ms",
        delta_description=since,
        delta_color="inverse",
        chart_data=trend["p99"].round(0),
        icon=":material/timer:",
        border=True,
        height="stretch",
        help=f"Objective: {slo:,.0f} ms",
    )
    grid.metric(
        "Error rate",
        f"{current['err']:.2%}",
        f"{round((current['err'] - first['err']) * 100, 2) + 0:+.2f} pts",
        delta_description=since,
        delta_color="inverse",
        chart_data=(trend["err"] * 100).round(3),
        icon=":material/report:",
        border=True,
        height="stretch",
    )
    grid.metric(
        "Availability · 30d",
        f"{budget['availability']:.3%}",
        f"{(budget['availability'] - data.SLO_AVAILABILITY) * 100:+.3f} pts",
        delta_description="vs. 99.95% SLO",
        chart_data=(trend["err"].rsub(1) * 100).round(4),
        icon=":material/verified:",
        border=True,
        height="stretch",
    )
    with grid.cell(column_span=2, row_span=2):
        with st.card(
            "p99 latency",
            icon=":material/timer:",
            caption=f"Slowest 1% of requests by region · objective {slo:,.0f} ms",
        ):
            st.echarts_chart(
                charts.latency(series["p99"], slo),
                height="stretch",
                alt=f"p99 latency by region for the {scope}, "
                f"{current['p99']:,.0f} ms against a {slo:,.0f} ms objective",
            )
    with grid.cell(row_span=2):
        remaining = budget["remaining"]
        with st.card(
            "Error budget",
            icon=":material/data_usage:",
            caption=f"30-day budget left · {scope}",
        ) as card:
            if remaining > 0.5:
                card.header_extras.badge("Healthy", color="green")
            elif remaining > 0.2:
                card.header_extras.badge(
                    "At risk", icon=":material/warning:", color="orange"
                )
            else:
                card.header_extras.badge(
                    "Exhausted", icon=":material/error:", color="red"
                )
            st.echarts_chart(
                charts.budget_gauge(remaining),
                height="stretch",
                alt=f"{remaining:.0%} of the 30-day error budget left",
            )
    with grid.cell(row_span=2):
        errors = data.error_classes(service, regions, end)
        with st.card(
            "Errors by class",
            icon=":material/stacked_bar_chart:",
            caption="Failed requests per minute · last 15 min",
        ):
            st.echarts_chart(
                charts.error_mix(errors),
                height="stretch",
                alt=f"Failed requests per minute by class for the {scope}",
            )


# =============================================================================
# Slow sections (incident API)
# =============================================================================


@st.fragment(parallel=True)
def incident_timeline() -> None:
    incidents = incidents_with_state()
    end = datetime.fromtimestamp(clock(), tz=UTC)
    start = end - timedelta(hours=24)
    st.echarts_chart(
        charts.incident_timeline(incidents, start, end),
        height=HEATMAP_HEIGHT - 52,
        alt=f"{len(incidents)} incidents in the last 24 hours, "
        f"{(incidents['status'] != 'Resolved').sum()} still open",
    )


@st.fragment(parallel=True, run_every="10s")
def services_wall(regions: tuple[str, ...], focused: str | None) -> None:
    snapshot = data.service_snapshot(regions, clock())
    # Cards need about 175px before "vs. 30m ago" is cut off; that still keeps
    # all 12 cards six across (two rows) from about 1280px wide.
    wall = st.grid(6, min_column_width=175, gap="small")
    for svc in snapshot.to_dict("records"):
        name, p99, slo = svc["service"], svc["p99"], svc["slo_p99"]
        focused_here = name == focused
        with wall.card(
            name, caption=f"{svc['team']} · tier {svc['tier']}", key=f"svc_{name}"
        ) as card:
            # The callback sets the page's service filter; rerunning the whole
            # app applies it outside this fragment too.
            if card.header_extras.button(
                "",
                icon=":material/filter_alt_off:"
                if focused_here
                else ":material/filter_alt:",
                type="tertiary",
                key=f"focus_{name}",
                help="Show all services"
                if focused_here
                else "Focus the page on this service",
                on_click=focus_service,
                args=(name,),
            ):
                st.rerun()
            status_badge(st, svc["status"], svc["status"])
            st.metric(
                "p99 latency",
                f"{p99:,.0f} ms",
                f"{round(p99 - svc['p99_30m_ago']) + 0:+,} ms",
                delta_color="inverse",
                delta_description="vs. 30m ago",
                chart_data=svc["p99_trend"],
                label_visibility="collapsed",
                height="stretch",
            )
            over_slo = " · :red[:material/arrow_upward: over SLO]" if p99 > slo else ""
            st.caption(
                f"{fmt_rps(svc['rps'])} req/s · {svc['err']:.2%} errors{over_slo}"
            )


@st.fragment(parallel=True)
def alerts(view: str) -> None:
    incidents = incidents_with_state()
    table = alerts_table(incidents, clock())
    if view == "Open":
        table = table[table["status"].map(lambda s: s[0] != "Resolved")]
    table = table.reset_index(drop=True)
    st.session_state.alerts_source = table
    st.dataframe(
        table,
        column_config=alerts_columns(
            "alerts_click",
            lambda: incident_drawer(
                st.session_state.alerts_source.iloc[st.session_state.alerts_click.row][
                    "id"
                ],
                clock(),
            ),
        ),
        hide_index=True,
        height="auto",
        key="alerts_table",
        alt="Incidents with severity, status, owner service, and budget burn",
    )


# =============================================================================
# Page
# =============================================================================

with st.container(horizontal=True, vertical_alignment="center", gap="medium"):
    with st.container(gap=None, width="content"):
        st.title("Pulse", icon=":material/monitor_heart:", anchor=False)
        st.caption("Payments platform · production · all times UTC")
    with st.container(
        horizontal=True, horizontal_alignment="right", vertical_alignment="center"
    ):
        for region, status in data.region_status().items():
            status_badge(st, f"{region} · {status}", status)

with st.container(horizontal=True, vertical_alignment="center"):
    region_choice = st.segmented_control(
        "Region",
        [ALL_REGIONS, *data.REGIONS],
        default=ALL_REGIONS,
        required=True,
        key="region",
        bind="query-params",
        label_visibility="collapsed",
        size="large",
    )
    service_choice = st.selectbox(
        "Service",
        [ALL_SERVICES, *data.SERVICE_NAMES],
        key="service",
        bind="query-params",
        label_visibility="collapsed",
        width=220,
    )
    window = st.segmented_control(
        "Window",
        list(data.WINDOWS),
        default=data.DEFAULT_WINDOW,
        required=True,
        key="window",
        bind="query-params",
        label_visibility="collapsed",
        size="large",
    )
    st.space("stretch")
    st.toggle(
        "Live",
        value=True,
        key="live",
        on_change=set_live,
        help="Pause to freeze every chart at the current moment.",
    )
    st.button(
        "Reset", icon=":material/restart_alt:", type="tertiary", on_click=reset_filters
    )

# Parallel fragments read this; create it before they start.
st.session_state.setdefault("acknowledged", set())

regions = data.REGIONS if region_choice == ALL_REGIONS else (region_choice,)
service = None if service_choice == ALL_SERVICES else service_choice

# Redecorate on every full run: paused, the fragment has no timer at all.
interval = "2s" if st.session_state.live else None
st.fragment(live_bento, run_every=interval)(service, regions, window)

heat_col, timeline_col = st.columns([3, 2])
with heat_col.card(
    "Latency hotspots",
    icon=":material/grid_on:",
    caption="p99 against each service's objective · click a cell to focus",
):
    grid_source = data.latency_grid(regions, clock(), window)
    st.session_state.heatmap_source = grid_source
    st.echarts_chart(
        charts.latency_heatmap(grid_source, service),
        on_select=focus_from_heatmap,
        key="latency_heatmap",
        height=HEATMAP_HEIGHT - 52,
        alt="p99 latency per service over time; payments-core and webhooks run "
        "over their objectives",
    )
with timeline_col.card(
    "Incident timeline",
    icon=":material/view_timeline:",
    caption="Last 24 hours · open incidents are thicker",
):
    with st.skeleton(height=HEATMAP_HEIGHT - 52):
        incident_timeline()

with st.container(horizontal=True, vertical_alignment="center"):
    st.subheader("Services", anchor=False, width="content")
    st.caption("Refreshes every 10 seconds · filter icon focuses the page")

with st.skeleton(height=2 * WALL_CARD_HEIGHT + 16):
    services_wall(regions, service)

with st.card(
    "Alerts",
    icon=":material/notifications_active:",
    caption="Open and recent incidents · Investigate opens the incident drawer",
) as card:
    alerts_view = card.header_extras.segmented_control(
        "Show",
        ["Open", "All"],
        default="Open",
        required=True,
        key="alerts_view",
        label_visibility="collapsed",
    )
    if card.header_extras.menu_button(
        ":material/more_vert:",
        [":material/support_agent: On-call now"],
        type="tertiary",
        key="alerts_menu",
        help="More options",
    ):
        on_call_drawer()
    rows = len(data.open_incidents()) if alerts_view == "Open" else len(data.INCIDENTS)
    with st.skeleton(height=table_height(rows)):
        alerts(alerts_view)
