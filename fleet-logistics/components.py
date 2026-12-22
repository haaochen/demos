"""Drawers and tables shared by the Atlas page."""

from __future__ import annotations

from typing import TYPE_CHECKING, Literal

import pandas as pd
import streamlit as st

import charts
import data

if TYPE_CHECKING:
    from datetime import datetime

BadgeColor = Literal["green", "orange", "gray", "red"]
STATUS_BADGES: dict[str, tuple[BadgeColor, str]] = {
    "On time": ("green", ":material/check_circle:"),
    "Late": ("orange", ":material/schedule:"),
    "In transit": ("gray", ":material/local_shipping:"),
    "Delayed": ("red", ":material/warning:"),
}


def status_badge(status: str) -> None:
    color, icon = STATUS_BADGES[status]
    st.badge(status, icon=icon, color=color)


@st.dialog("Shipment journey", position="right", width=520, icon=":material/route:")
def journey_drawer(shipment: pd.Series, now: datetime) -> None:
    """Route, facts, and scan events for one shipment."""
    with st.container(horizontal=True, vertical_alignment="center", gap="small"):
        st.markdown(f"**{shipment['shipment_id']}**", width="content")
        status_badge(shipment["status"])
        for issue in shipment["issues"]:
            st.badge(issue, color="gray")
    st.caption(
        f"{shipment['hub']} → {shipment['destination']} · {shipment['customer']}"
    )

    progress = float(shipment["progress"])
    st.pydeck_chart(
        charts.route_map(shipment, progress),
        height=210,
        alt=f"Route from {shipment['hub']} to {shipment['destination']}, "
        f"{progress:.0%} of the way",
    )
    arrived = pd.notna(shipment["delivered"])
    st.progress(
        progress,
        text=f"Arrived {shipment['eta']:%a %b %-d, %H:%M}"
        if arrived
        else f"{progress:.0%} of the way · ETA {shipment['eta']:%a %b %-d, %H:%M}",
    )
    st.table(
        {
            ":material/local_shipping: Carrier": (
                f"{shipment['carrier']} · {shipment['mode']}"
            ),
            ":material/inventory_2: Load": f"{shipment['pallets']} pallets",
            ":material/straighten: Distance": f"{shipment['distance_km']:,.0f} km",
            ":material/event: Promised": f"{shipment['promised']:%a %b %-d, %H:%M}",
            ":material/timer: Behind promise": f"{shipment['delay_h']:.1f} h",
        },
        border="horizontal",
        alt="Shipment facts",
    )

    st.markdown("**Scan events**")
    events = data.journey(shipment, now)
    done = [e for e in events if e["done"]]
    upcoming = [e for e in events if not e["done"]]
    for event in done:
        state = "error" if event.get("issue") else "complete"
        with st.status(event["label"], state=state, type="step", expanded=True):
            st.caption(f"{event['at']:%a %b %-d, %H:%M} · {event['detail']}")
    if upcoming:
        nxt = upcoming[0]
        # Not a ``with`` block: leaving one marks a running status complete.
        step = st.status(
            f"Next: {nxt['label']}", state="running", type="step", expanded=True
        )
        step.caption(f"Expected {nxt['at']:%a %b %-d, %H:%M} · {nxt['detail']}")
