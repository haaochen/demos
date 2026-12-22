"""Chart and map builders for the Atlas control tower.

ECharts options take their colors from the theme: series follow
``chartCategoricalColors`` in order. Charts that need fixed identities (each
carrier keeps one color everywhere, statuses use the semantic colors) read the
active theme's palette from the config with ``theme_colors``, so they still
change with the light/dark toggle and never hard-code a hex value.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import numpy as np
import pandas as pd
import pydeck as pdk
import streamlit as st

import data

CHART_HEIGHT = 300
FLOW_HEIGHT = 320
TABLE_HEIGHT = 420
# Lanes below this share of on-time deliveries are drawn in the highlight color.
AT_RISK = 0.8
# Carrier -> slot in chartCategoricalColors. Slot 2 (orange) is the highlight
# color, so no carrier takes it.
CARRIER_SLOTS = {
    "Nordline": 0,
    "Velo Freight": 2,
    "Transalp": 3,
    "Kestrel": 4,
    "Brightway": 5,
}
HIGHLIGHT_SLOT = 1
# Hub label placement on the network map.
LABEL_ANCHORS = {"Rotterdam": "end", "Antwerp": "end", "Duisburg": "start"}
LABEL_OFFSETS = {"Rotterdam": [-14, -9], "Antwerp": [-14, 9], "Duisburg": [16, 5]}


@dataclass(frozen=True)
class ThemeColors:
    dark: bool
    palette: list[str]
    text: str
    muted: str
    background: str
    surface: str
    border: str
    green: str
    red: str
    orange: str
    gray: str
    blue: str

    def carrier(self, carrier: str) -> str:
        return self.palette[CARRIER_SLOTS[carrier]]

    @property
    def highlight(self) -> str:
        return self.palette[HIGHLIGHT_SLOT]

    def status(self, status: str) -> str:
        return {
            "On time": self.green,
            "Late": self.orange,
            "In transit": self.gray,
            "Delayed": self.red,
        }[status]


def theme_colors() -> ThemeColors:
    """Colors of the active light or dark theme section in ``config.toml``."""
    mode = "dark" if st.context.theme.type == "dark" else "light"

    def option(name: str) -> str:
        return str(st.get_option(f"theme.{mode}.{name}"))

    return ThemeColors(
        dark=mode == "dark",
        palette=list(st.get_option(f"theme.{mode}.chartCategoricalColors")),
        text=option("textColor"),
        muted=option("grayColor"),
        background=option("backgroundColor"),
        surface=option("secondaryBackgroundColor"),
        border=option("borderColor"),
        green=option("greenColor"),
        red=option("redColor"),
        orange=option("orangeColor"),
        gray=option("grayColor"),
        blue=option("blueColor"),
    )


def _rgb(hex_color: str, alpha: int = 255) -> list[int]:
    h = hex_color.lstrip("#")
    return [int(h[i : i + 2], 16) for i in (0, 2, 4)] + [alpha]


def pct(value: float | None, digits: int = 1) -> str:
    return "—" if value is None or pd.isna(value) else f"{value:.{digits}%}"


# =============================================================================
# Map
# =============================================================================


def network_map(
    hubs: pd.DataFrame,
    lanes: pd.DataFrame,
    scope: data.Scope | None,
    *,
    three_d: bool,
) -> pdk.Deck:
    """Hubs, destinations, and lanes; the scope's hub or lane stands out."""
    colors = theme_colors()
    base = _rgb(colors.palette[0])
    hot = _rgb(colors.highlight)
    faded = 38
    max_lane = max(int(lanes["shipments"].max()), 1)
    max_hub = max(int(hubs["shipments"].max()), 1)

    lanes = lanes.copy()
    lanes["src"] = lanes["hub"].map(lambda h: [data.HUBS[h][1], data.HUBS[h][0]])
    lanes["dst"] = lanes["destination"].map(
        lambda d: [data.DESTINATIONS[d][1], data.DESTINATIONS[d][0]]
    )
    in_scope = pd.Series(True, index=lanes.index)
    if scope:
        in_scope = lanes["hub"] == scope.hub
        if scope.destination:
            in_scope &= lanes["destination"] == scope.destination
    at_risk = lanes["on_time"].fillna(1) < AT_RISK
    lanes["color"] = [
        [*(hot if risky else base)[:3], (245 if risky else 170) if keep else faded]
        for risky, keep in zip(at_risk, in_scope, strict=True)
    ]
    lanes["arc_width"] = np.where(
        lanes["shipments"] > 0, 1 + 5 * np.sqrt(lanes["shipments"] / max_lane), 0
    )
    lanes["title"] = lanes["hub"] + " → " + lanes["destination"]
    lanes["line1"] = lanes["shipments"].map(lambda n: f"{n:,} shipments")
    lanes["line2"] = [
        f"{pct(r)} on time · {d} delayed now"
        for r, d in zip(lanes["on_time"], lanes["delayed"], strict=True)
    ]

    hubs = hubs.copy()
    hubs["position"] = hubs["hub"].map(lambda h: [data.HUBS[h][1], data.HUBS[h][0]])
    selected = hubs["hub"] == (scope.hub if scope else None)
    hubs["fill"] = [
        hot if is_selected else [*base[:3], 235 if not scope else 120]
        for is_selected in selected
    ]
    hubs["radius"] = 26_000 + 52_000 * np.sqrt(hubs["shipments"] / max_hub)
    hubs["elevation"] = hubs["shipments"] / max_hub * 220_000
    hubs["title"] = hubs["hub"] + " hub"
    # Rotterdam, Antwerp, and Duisburg sit close together, so their labels fan out.
    hubs["anchor"] = hubs["hub"].map(LABEL_ANCHORS).fillna("middle")
    hubs["offset"] = hubs["hub"].map(lambda h: LABEL_OFFSETS.get(h, [0, -20]))
    hubs["line1"] = hubs["shipments"].map(lambda n: f"{n:,} shipments")
    hubs["line2"] = [
        f"{pct(r)} on time · {d} delayed now"
        for r, d in zip(hubs["on_time"], hubs["delayed"], strict=True)
    ]

    destinations = pd.DataFrame(
        [
            {"city": c, "position": [lon, lat]}
            for c, (lat, lon) in data.DESTINATIONS.items()
        ]
    )
    label_color = _rgb(colors.text, 230)
    halo = _rgb(colors.background, 210)

    layers = [
        pdk.Layer(
            "ArcLayer",
            id="lanes",
            data=lanes,
            get_source_position="src",
            get_target_position="dst",
            get_source_color="color",
            get_target_color="color",
            # ArcLayer widths are in pixels by default. pydeck turns any string
            # argument into an expression, so ``width_units="pixels"`` breaks it.
            get_width="arc_width",
            get_height=0.32,
            pickable=True,
            auto_highlight=True,
            highlight_color=[*hot[:3], 255],
        ),
        pdk.Layer(
            "ScatterplotLayer",
            id="destinations",
            data=destinations,
            get_position="position",
            get_radius=7_500,
            get_fill_color=_rgb(colors.gray, 200),
            stroked=True,
            get_line_color=halo,
            line_width_min_pixels=1,
            pickable=False,
        ),
    ]
    if three_d:
        layers.append(
            pdk.Layer(
                "ColumnLayer",
                id="hub_columns",
                data=hubs,
                get_position="position",
                get_elevation="elevation",
                radius=16_000,
                disk_resolution=24,
                get_fill_color="fill",
                extruded=True,
                pickable=True,
                auto_highlight=True,
            )
        )
    else:
        layers.append(
            pdk.Layer(
                "ScatterplotLayer",
                id="hubs",
                data=hubs,
                get_position="position",
                get_radius="radius",
                get_fill_color="fill",
                stroked=True,
                get_line_color=halo,
                line_width_min_pixels=2,
                pickable=True,
                auto_highlight=True,
                highlight_color=[*hot[:3], 255],
            )
        )
    layers.append(
        pdk.Layer(
            "TextLayer",
            id="hub_labels",
            data=hubs,
            get_position="position",
            get_text="hub",
            get_size=13,
            get_color=label_color,
            get_pixel_offset="offset",
            get_text_anchor="anchor",
            get_alignment_baseline='"center"',
            # Quoted: pydeck turns bare strings into expressions.
            font_family='"Manrope, sans-serif"',
            font_weight=700,
            outline_width=3,
            outline_color=halo,
            font_settings={"sdf": True},
            # Draw labels over the hub dots instead of depth-testing against them.
            parameters={"depthCompare": "always"},
            pickable=False,
        )
    )
    return pdk.Deck(
        map_style=None,  # Follows the Streamlit light or dark theme
        initial_view_state=pdk.ViewState(
            latitude=48.9,
            longitude=9.6,
            zoom=3.75,
            pitch=42 if three_d else 0,
            bearing=-8 if three_d else 0,
        ),
        layers=layers,
        tooltip={
            "html": "<b>{title}</b><br/>{line1}<br/>{line2}",
            "style": {
                "backgroundColor": colors.background,
                "color": colors.text,
                "border": f"1px solid {colors.border}",
                "borderRadius": "10px",
                "fontFamily": "Manrope, sans-serif",
                "fontSize": "13px",
                "padding": "8px 10px",
                "boxShadow": "0 6px 20px rgba(0,0,0,0.18)",
            },
        },
    )


def route_map(shipment: pd.Series, progress: float) -> pdk.Deck:
    """One lane with the truck's current position along it."""
    colors = theme_colors()
    hub_lat, hub_lon, _ = data.HUBS[shipment["hub"]]
    dst_lat, dst_lon = data.DESTINATIONS[shipment["destination"]]
    here = [
        hub_lon + (dst_lon - hub_lon) * progress,
        hub_lat + (dst_lat - hub_lat) * progress,
    ]
    stops = pd.DataFrame(
        [
            {"name": shipment["hub"], "position": [hub_lon, hub_lat]},
            {"name": shipment["destination"], "position": [dst_lon, dst_lat]},
        ]
    )
    route = pd.DataFrame([{"path": [[hub_lon, hub_lat], [dst_lon, dst_lat]]}])
    truck = pd.DataFrame([{"position": here}])
    halo = _rgb(colors.background, 230)
    return pdk.Deck(
        map_style=None,
        initial_view_state=pdk.ViewState(
            latitude=(hub_lat + dst_lat) / 2,
            longitude=(hub_lon + dst_lon) / 2,
            zoom=max(2.5, 7.2 - np.log2(max(shipment["distance_km"], 120) / 60)),
        ),
        layers=[
            pdk.Layer(
                "PathLayer",
                id="route",
                data=route,
                get_path="path",
                get_color=_rgb(colors.palette[0], 200),
                # Path widths are in meters; the pixel floor keeps the line visible.
                get_width=2_000,
                width_min_pixels=3,
                get_dash_array=[3, 2],
                dash_justified=True,
                extensions=[{"@@type": "PathStyleExtension", "dash": True}],
            ),
            pdk.Layer(
                "ScatterplotLayer",
                id="stops",
                data=stops,
                get_position="position",
                get_radius=4_000,
                radius_min_pixels=6,
                radius_max_pixels=6,
                get_fill_color=_rgb(colors.palette[0]),
                stroked=True,
                get_line_color=halo,
                line_width_min_pixels=2,
            ),
            pdk.Layer(
                "ScatterplotLayer",
                id="truck",
                data=truck,
                get_position="position",
                get_radius=6_000,
                radius_min_pixels=8,
                radius_max_pixels=8,
                get_fill_color=_rgb(colors.highlight),
                stroked=True,
                get_line_color=halo,
                line_width_min_pixels=3,
            ),
            pdk.Layer(
                "TextLayer",
                id="stop_labels",
                data=stops,
                get_position="position",
                get_text="name",
                get_size=12,
                get_color=_rgb(colors.text, 230),
                get_pixel_offset=[0, -16],
                font_family='"Manrope, sans-serif"',
                font_weight=700,
                outline_width=3,
                outline_color=halo,
                font_settings={"sdf": True},
            ),
        ],
    )


# =============================================================================
# ECharts
# =============================================================================


def on_time_trend(daily: pd.DataFrame, carriers: list[str]) -> dict:
    """On-time rate per carrier; ``daily`` has a ``day`` column plus one per carrier."""
    colors = theme_colors()
    series: list[dict[str, Any]] = [
        {
            "type": "line",
            "name": carrier,
            "encode": {"x": "day", "y": carrier},
            "showSymbol": False,
            "smooth": 0.25,
            "lineStyle": {"width": 2},
            "color": colors.carrier(carrier),
            "emphasis": {"focus": "series"},
            "connectNulls": True,
        }
        for carrier in carriers
    ]
    if series:
        series[0]["markLine"] = {
            "symbol": "none",
            "data": [{"yAxis": data.ON_TIME_TARGET, "name": "Target"}],
            "label": {"formatter": "Target 90%", "position": "insideStartTop"},
        }
    return {
        "dataset": {"source": daily},
        # A scrolling legend stays on one line in narrow cards.
        "legend": {
            "type": "scroll",
            "top": 0,
            "left": 0,
            "icon": "roundRect",
            "itemWidth": 12,
        },
        "grid": {"top": 40, "left": 8, "right": 16, "bottom": 8, "containLabel": True},
        "tooltip": {"trigger": "axis", "valueFormatter": "percent"},
        "xAxis": {"type": "time", "splitLine": {"show": False}},
        "yAxis": {
            "type": "value",
            "min": 0.6,
            "max": 1,
            "interval": 0.1,
            "axisLabel": {"formatter": "percent"},
        },
        "series": series,
    }


def promise_histogram(delivered: pd.DataFrame) -> dict:
    """Delivered shipments by hours early (negative) or late (positive)."""
    edges = list(range(-12, 26, 2))
    clipped = delivered["delay_h"].clip(edges[0], edges[-1] - 0.01)
    binned = pd.cut(clipped, edges, right=False, labels=edges[:-1])
    counts = binned.value_counts().reindex(edges[:-1], fill_value=0)
    labels = [f"{e:+d} h" if e else "0 h" for e in edges[:-1]]
    labels[-1] = f"{edges[-2]}+ h"  # The last bin holds everything later
    hist = pd.DataFrame(
        {
            "offset": labels,
            "On time": [c if e < 0 else 0 for e, c in zip(edges, counts, strict=False)],
            "Late": [c if e >= 0 else 0 for e, c in zip(edges, counts, strict=False)],
        }
    )
    colors = theme_colors()
    bar = {"type": "bar", "stack": "count", "barCategoryGap": "12%"}
    return {
        "dataset": {"source": hist},
        "legend": {"top": 0, "left": 0, "icon": "roundRect", "itemWidth": 12},
        "grid": {"top": 40, "left": 8, "right": 16, "bottom": 8, "containLabel": True},
        "tooltip": {"trigger": "axis", "valueFormatter": "%,d shipments"},
        "xAxis": {"type": "category", "axisLabel": {"interval": 2}},
        "yAxis": {"type": "value", "axisLabel": {"formatter": "compact"}},
        "series": [
            {
                **bar,
                "name": "On time",
                "encode": {"x": "offset", "y": "On time"},
                "color": colors.palette[0],
                "markLine": {
                    "symbol": "none",
                    "data": [{"xAxis": "0 h"}],
                    "label": {"formatter": "Promise", "position": "end"},
                },
            },
            {
                **bar,
                "name": "Late",
                "encode": {"x": "offset", "y": "Late"},
                "color": colors.highlight,
            },
        ],
    }


def flow_sankey(scoped: pd.DataFrame) -> tuple[dict, list[dict]]:
    """Hub → carrier → status flows, and the node list for mapping selections."""
    colors = theme_colors()
    hubs = [h for h in data.HUBS if h in set(scoped["hub"])]
    carriers = [c for c in data.CARRIERS if c in set(scoped["carrier"])]
    statuses = [s for s in data.STATUSES if s in set(scoped["status"])]
    nodes = (
        [{"name": h, "kind": "hub", "itemStyle": {"color": colors.muted}} for h in hubs]
        + [
            {"name": c, "kind": "carrier", "itemStyle": {"color": colors.carrier(c)}}
            for c in carriers
        ]
        + [
            {"name": s, "kind": "status", "itemStyle": {"color": colors.status(s)}}
            for s in statuses
        ]
    )
    links = []
    for pair in (["hub", "carrier"], ["carrier", "status"]):
        counts = scoped.groupby(pair).size()
        links += [
            {"source": source, "target": target, "value": int(value)}
            for source, target, value in zip(
                counts.index.get_level_values(0),
                counts.index.get_level_values(1),
                counts,
                strict=True,
            )
        ]
    option = {
        "tooltip": {"trigger": "item", "valueFormatter": "%,d shipments"},
        "series": [
            {
                "type": "sankey",
                "left": 4,
                "right": 96,
                "top": 8,
                "bottom": 8,
                "nodeWidth": 12,
                "nodeGap": 14,
                "draggable": False,
                "selectedMode": "single",
                "emphasis": {"focus": "adjacency"},
                "lineStyle": {"color": "gradient", "opacity": 0.22, "curveness": 0.5},
                "label": {"fontSize": 12},
                "levels": [{"depth": 2, "label": {"position": "right"}}],
                "data": [{k: v for k, v in n.items() if k != "kind"} for n in nodes],
                "links": links,
            }
        ],
    }
    return option, nodes


def daily_volume(daily: pd.DataFrame) -> dict:
    """Shipments picked up per day, for the hub card."""
    return {
        "dataset": {"source": daily[["day", "picked_up"]]},
        "grid": {"top": 8, "left": 4, "right": 4, "bottom": 4, "containLabel": True},
        "tooltip": {"trigger": "axis", "valueFormatter": "%,d shipments"},
        "xAxis": {"type": "time", "splitLine": {"show": False}},
        "yAxis": {"type": "value", "splitNumber": 3},
        "series": [
            {
                "type": "bar",
                "name": "Picked up",
                "encode": {"x": "day", "y": "picked_up"},
                "barMaxWidth": 10,
            }
        ],
    }
