"""Badges, drawers, and the alerts table for the Pulse console."""

from __future__ import annotations

from typing import Any, Literal

import pandas as pd
import streamlit as st

import charts
import data

BadgeColor = Literal[
    "red", "orange", "yellow", "blue", "green", "violet", "gray", "grey", "primary"
]

STATUS_BADGE: dict[str, tuple[BadgeColor, str]] = {
    # Status -> (badge color, Material icon). The text always names the status.
    "Operational": ("green", ":material/check_circle:"),
    "Degraded": ("orange", ":material/warning:"),
    "Partial outage": ("red", ":material/error:"),
}
SEVERITY_OPTIONS = ["SEV1", "SEV2", "SEV3"]
INCIDENT_STATUSES = ["Firing", "Acknowledged", "Resolved"]
INVESTIGATE = ":material/troubleshoot: Investigate"

ON_CALL = {
    ":material/hub: Edge": "Sam Rivera · until 18:00 UTC",
    ":material/payments: Payments": "Tomás Varga · until 22:00 UTC",
    ":material/shield: Risk": "Ana Okafor · until 20:00 UTC",
    ":material/settings_ethernet: Platform": "Priya Raman · until 21:00 UTC",
    ":material/badge: Identity": "Mei Chen · until 23:00 UTC",
    ":material/database: Data": "Leo Martin · until 19:00 UTC",
}


def status_badge(container: Any, label: str, status: str, **kwargs: Any) -> None:
    color, icon = STATUS_BADGE[status]
    container.badge(label, icon=icon, color=color, **kwargs)


def acknowledged() -> set[str]:
    return st.session_state.setdefault("acknowledged", set())


def incidents_with_state() -> pd.DataFrame:
    """The incident log with this session's acknowledgements applied."""
    incidents = data.load_incidents().copy()
    acked = incidents["id"].isin(acknowledged()) & (incidents["status"] == "Firing")
    incidents.loc[acked, "status"] = "Acknowledged"
    return incidents


def alerts_table(incidents: pd.DataFrame, end: float) -> pd.DataFrame:
    """Rows for the alerts table, newest first, open incidents on top."""
    now = pd.Timestamp(end, unit="s", tz="UTC")
    table = incidents.assign(
        open=incidents["status"] != "Resolved",
        duration=(incidents["ended"].fillna(now) - incidents["started"])
        .dt.total_seconds()
        .div(60)
        .round(0),
        severity=incidents["severity"].map(lambda s: [s]),
        status=incidents["status"].map(lambda s: [s]),
        action=INVESTIGATE,
    ).sort_values(["open", "started"], ascending=[False, False])
    return table[
        [
            "id",
            "severity",
            "title",
            "service",
            "region",
            "status",
            "started",
            "duration",
            "budget_burn",
            "tags",
            "action",
        ]
    ].reset_index(drop=True)


def alerts_columns(click_key: str, on_click: Any) -> dict[str, Any]:
    return {
        "id": st.column_config.TextColumn("Incident", pinned=True, width="small"),
        "severity": st.column_config.MultiselectColumn(
            "Sev", options=SEVERITY_OPTIONS, color=["red", "orange", "yellow"]
        ),
        "title": st.column_config.TextColumn("Summary", width="medium"),
        "service": st.column_config.TextColumn("Service"),
        "region": st.column_config.TextColumn("Region"),
        "status": st.column_config.MultiselectColumn(
            "Status", options=INCIDENT_STATUSES, color=["red", "blue", "gray"]
        ),
        "started": st.column_config.DatetimeColumn("Started", format="HH:mm"),
        "duration": st.column_config.NumberColumn("Duration", format="%d min"),
        "budget_burn": st.column_config.ProgressColumn(
            "Budget burn",
            help="Share of the service's 30-day error budget this incident used.",
            format="percent",
            min_value=0,
            max_value=0.25,
        ),
        "tags": st.column_config.MultiselectColumn("Tags", color="auto"),
        "action": st.column_config.ButtonColumn(
            "Action", type="tertiary", key=click_key, on_click=on_click
        ),
    }


def acknowledge(inc_id: str) -> None:
    acknowledged().add(inc_id)
    st.toast(f"{inc_id} acknowledged", icon=":material/notifications_off:")


def incident_drawer(inc_id: str, end: float) -> None:
    """Open the drawer for one incident, titled with its ID and summary."""
    inc = data.incident_by_id(inc_id)
    # The title is fixed when the dialog is created, so create one per call.
    drawer = st.dialog(f"{inc_id} · {inc.title}", position="right", width=620)
    drawer(_incident_body)(inc_id, end)


def _incident_body(inc_id: str, end: float) -> None:
    incidents = incidents_with_state()
    row = incidents[incidents["id"] == inc_id].to_dict("records")[0]
    inc = data.incident_by_id(inc_id)
    service = data.BY_NAME[inc.service]

    with st.container(horizontal=True, gap="small"):
        severity_color: dict[int, BadgeColor] = {1: "red", 2: "orange", 3: "yellow"}
        st.badge(
            f"SEV{inc.severity}",
            icon=":material/crisis_alert:",
            color=severity_color[inc.severity],
        )
        status_color: dict[str, BadgeColor] = {
            "Firing": "red",
            "Acknowledged": "blue",
            "Resolved": "gray",
        }
        st.badge(row["status"], color=status_color[row["status"]])
        st.badge(f"{inc.service} · {inc.region}", icon=":material/dns:", color="gray")
    st.caption(inc.impact)

    started = row["started"]
    ended = row["ended"] if pd.notna(row["ended"]) else None
    stop = ended if ended is not None else pd.Timestamp(end, unit="s", tz="UTC")
    minutes = int((stop - started).total_seconds() // 60)
    st.table(
        {
            ":material/schedule: Started": started.strftime("%H:%M UTC"),
            ":material/timer: Duration": f"{minutes} min"
            + ("" if ended is not None else " (open)"),
            ":material/person: Commander": inc.commander,
            ":material/local_fire_department: Budget burn": (
                f"{inc.budget_burn:.0%} of the 30-day budget"
            ),
            ":material/sell: Tags": " ".join(f":gray-badge[{t}]" for t in inc.tags),
        },
        border="horizontal",
        alt=f"Summary of incident {inc_id}",
    )

    st.markdown("**Related metrics**")
    metrics = data.incident_metrics(inc_id, end)
    st.echarts_chart(
        charts.incident_metrics(metrics, started, ended, service.slo_p99),
        height=260,
        alt=f"{inc.service} p99 latency and error rate in {inc.region} "
        f"around {inc_id}, elevated during the incident",
    )

    st.markdown("**Runbook**")
    if inc.runbook:
        for label, state, detail in inc.runbook:
            # Only the step in progress opens, so the timeline stays short.
            with st.status(
                label, state=state, type="step", expanded=state == "running"
            ):
                st.caption(detail)
    else:
        with st.status(
            "Resolved and handed to the postmortem", state="complete", type="step"
        ):
            st.caption(f"Owner: {inc.commander}")

    with st.container(horizontal=True, horizontal_alignment="right"):
        if row["status"] == "Firing":
            if st.button(
                "Acknowledge",
                icon=":material/notifications_off:",
                type="primary",
                key=f"ack_{inc_id}",
            ):
                acknowledge(inc_id)
                st.rerun()
        else:
            st.button(
                "Acknowledged" if row["status"] == "Acknowledged" else "Resolved",
                icon=":material/check:",
                disabled=True,
                key=f"ack_{inc_id}",
            )


@st.dialog("On-call now", position="right", width=420)
def on_call_drawer() -> None:
    st.caption("Primary on-call per team. Pages escalate after 5 minutes.")
    st.table(ON_CALL, border="horizontal", alt="Primary on-call engineer per team")
