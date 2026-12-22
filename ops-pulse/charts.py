"""Apache ECharts option builders for the Pulse console.

Series colors come from ``chartCategoricalColors`` in ``.streamlit/config.toml``
in a fixed order: regions and error classes keep their slot when a filter hides
some of them. Every chart reads its dataframe from ``dataset.source`` (sent as
Arrow, shown under **Show data**), except the gauge and the timeline, whose
series types don't read datasets. ``useUTC`` keeps time axes and tooltips in
UTC, like the rest of the page.
"""

from __future__ import annotations

import math
from datetime import datetime
from typing import Any

import pandas as pd

import data

_LEGEND = {
    "top": 0,
    "left": 0,
    "icon": "roundRect",
    "itemWidth": 10,
    "itemHeight": 10,
    "itemGap": 14,
}
_GRID = {"left": 4, "right": 8, "top": 32, "bottom": 4, "containLabel": True}
# Status hues for incident severity in the timeline. The labels carry the
# severity in text too, so the color is never the only cue.
_SEVERITY_COLOR = {1: "#FF5F6D", 2: "#F59F42", 3: "#E2C044"}
_MARKER_GRAY = "#7D8699"


def _time_axis() -> dict[str, Any]:
    return {
        "type": "time",
        "splitLine": {"show": False},
        "axisLabel": {"hideOverlap": True},
    }


def _empty_marker_series(**marks: Any) -> dict[str, Any]:
    """A data-less series that only draws mark lines or areas.

    It has its own color, so it takes no palette slot from the data series.
    """
    return {
        "name": "Markers",
        "type": "line",
        "data": [],
        "silent": True,
        "itemStyle": {"color": _MARKER_GRAY},
        "tooltip": {"show": False},
        **marks,
    }


def _slo_line(value: float, label: str) -> dict[str, Any]:
    return {
        "silent": True,
        "symbol": ["none", "none"],
        "lineStyle": {"color": _SEVERITY_COLOR[1], "type": "dashed", "width": 1},
        "label": {
            "position": "insideStartTop",
            "formatter": label,
            "fontSize": 11,
        },
        "data": [{"yAxis": value}],
    }


def throughput(rps: pd.DataFrame) -> dict[str, Any]:
    """Requests per second, stacked by region."""
    return {
        "useUTC": True,
        "dataset": {"source": rps},
        "tooltip": {"trigger": "axis", "valueFormatter": "%,d req/s"},
        "legend": {**_LEGEND, "data": list(data.REGIONS)},
        "grid": _GRID,
        "xAxis": _time_axis(),
        "yAxis": {"type": "value", "axisLabel": {"formatter": "compact"}},
        "series": [
            {
                "name": region,
                "type": "line",
                "stack": "rps",
                "showSymbol": False,
                "smooth": 0.3,
                "lineStyle": {"width": 1.5},
                "areaStyle": {"opacity": 0.1},
                "emphasis": {"focus": "series"},
                "encode": {"x": "time", "y": region},
            }
            for region in data.REGIONS
        ],
    }


def latency(p99: pd.DataFrame, slo: float) -> dict[str, Any]:
    """p99 latency per region with the latency objective as a threshold line."""
    peak = float(p99[list(data.REGIONS)].max().max())
    top = max(peak, slo) * 1.15 if pd.notna(peak) else slo * 1.5
    # A round maximum keeps ECharts' tick interval from leaving a cramped last
    # label, and it keeps the objective line in view.
    step = 50 if top < 200 else 100 if top < 1000 else 500
    top = math.ceil(top / step) * step
    series: list[dict[str, Any]] = [
        {
            "name": region,
            "type": "line",
            "showSymbol": False,
            "smooth": 0.3,
            "lineStyle": {"width": 1.5},
            "emphasis": {"focus": "series"},
            "encode": {"x": "time", "y": region},
        }
        for region in data.REGIONS
    ]
    series.append(_empty_marker_series(markLine=_slo_line(slo, f"SLO {slo:,.0f} ms")))
    return {
        "useUTC": True,
        "dataset": {"source": p99},
        "tooltip": {"trigger": "axis", "valueFormatter": "%,d ms"},
        "legend": {**_LEGEND, "data": list(data.REGIONS)},
        "grid": _GRID,
        "xAxis": _time_axis(),
        "yAxis": {
            "type": "value",
            "max": top,
            "axisLabel": {"formatter": "{value} ms"},
        },
        "series": series,
    }


def error_mix(errors: pd.DataFrame) -> dict[str, Any]:
    """Failed requests per minute, stacked by error class."""
    return {
        "dataset": {"source": errors},
        "tooltip": {"trigger": "axis", "valueFormatter": "%,d"},
        "legend": {**_LEGEND, "data": list(data.ERROR_CLASSES)},
        "grid": _GRID,
        "xAxis": {
            "type": "category",
            "axisLabel": {"hideOverlap": True},
            "axisTick": {"show": False},
        },
        "yAxis": {"type": "value", "axisLabel": {"formatter": "compact"}},
        "series": [
            {
                "name": name,
                "type": "bar",
                "stack": "errors",
                "barWidth": "62%",
                "emphasis": {"focus": "series"},
                "encode": {"x": "minute", "y": name},
            }
            for name in data.ERROR_CLASSES
        ],
    }


def budget_gauge(remaining: float) -> dict[str, Any]:
    """The share of the 30-day error budget that is left, as a progress arc."""
    return {
        "series": [
            {
                "type": "gauge",
                "startAngle": 215,
                "endAngle": -35,
                "min": 0,
                "max": 100,
                "radius": "92%",
                "center": ["50%", "56%"],
                "progress": {"show": True, "width": 14, "roundCap": True},
                "axisLine": {
                    "roundCap": True,
                    "lineStyle": {"width": 14, "color": [[1, "#1C2230"]]},
                },
                "axisTick": {"show": False},
                "splitLine": {"show": False},
                "axisLabel": {"show": False},
                "pointer": {"show": False},
                "anchor": {"show": False},
                "title": {"offsetCenter": [0, "34%"], "fontSize": 12},
                "detail": {
                    "valueAnimation": True,
                    "offsetCenter": [0, "0%"],
                    "fontSize": 30,
                    "fontWeight": 600,
                    "formatter": "{value}%",
                },
                "data": [{"value": round(remaining * 100), "name": "budget left"}],
            }
        ]
    }


def latency_heatmap(grid: pd.DataFrame, focused: str | None) -> dict[str, Any]:
    """p99 relative to each service's objective, one row per service.

    The focused service's label is bold and accent-colored. Clicking a cell
    selects its service.
    """
    services = list(reversed(data.SERVICE_NAMES))  # First service on top
    return {
        "dataset": {"source": grid},
        "tooltip": {
            "position": "top",
            "formatter": "{@service} · {@bucket} UTC<br/>p99 {@p99} ms "
            "({@ratio}x objective)",
        },
        "grid": {"left": 4, "right": 8, "top": 40, "bottom": 4, "containLabel": True},
        "xAxis": {
            "type": "category",
            "axisTick": {"show": False},
            "axisLine": {"show": False},
            "axisLabel": {"hideOverlap": True},
        },
        "yAxis": {
            "type": "category",
            "data": [
                {"value": s, "textStyle": {"fontWeight": 700, "color": "#7AA2FF"}}
                if s == focused
                else s
                for s in services
            ],
            "axisTick": {"show": False},
            "axisLine": {"show": False},
        },
        "visualMap": {
            "min": 0.25,
            "max": 1.25,
            "dimension": 3,
            "orient": "horizontal",
            "right": 0,
            "top": 0,
            "itemWidth": 10,
            "itemHeight": 140,
            "text": ["over objective", "fast"],
            "textGap": 8,
            "precision": 1,
        },
        "series": [
            {
                "type": "heatmap",
                "encode": {"x": "bucket", "y": "service", "itemName": "cell"},
                "selectedMode": "single",
                # The theme draws the gaps in the page color and outlines the
                # selected cell; this only widens the gaps.
                "itemStyle": {"borderWidth": 2},
                "emphasis": {"itemStyle": {"borderColor": "#E6E9F0"}},
                "progressive": 0,
            }
        ],
    }


def incident_timeline(
    incidents: pd.DataFrame, start: datetime, end: datetime
) -> dict[str, Any]:
    """Incidents in the last 24 hours as Gantt lanes, one lane per service."""
    involved = set(incidents["service"])
    # Category axes run bottom to top, so reverse to put tier-0 services on top.
    lanes = [s for s in reversed(data.SERVICE_NAMES) if s in involved]
    items = []
    for row in incidents.to_dict("records"):
        is_open = pd.isna(row["ended"])
        stop = end if is_open else row["ended"]
        items.append(
            {
                "name": f"{row['id']} · {row['severity']} · {row['title']} "
                f"({row['region']})",
                "coords": [[row["started"], row["service"]], [stop, row["service"]]],
                "lineStyle": {
                    "color": _SEVERITY_COLOR[int(row["severity"][-1])],
                    "width": 14 if is_open else 10,
                    "opacity": 1,
                    "cap": "round",
                },
                # An open incident ends at the right edge, so label its start.
                "label": {
                    "formatter": f"{row['severity']} · open"
                    if is_open
                    else row["severity"],
                    "position": "start" if is_open else "end",
                },
            }
        )
    return {
        "useUTC": True,
        "tooltip": {"formatter": "{b}"},
        "grid": {"left": 10, "right": 48, "top": 12, "bottom": 4, "containLabel": True},
        "xAxis": {
            **_time_axis(),
            "min": start,
            "max": end,
            "axisLabel": {"hideOverlap": True, "formatter": "{HH}:{mm}"},
        },
        "yAxis": {
            "type": "category",
            "data": lanes,
            "axisTick": {"show": False},
            "axisLine": {"show": False},
            "splitLine": {"show": True, "lineStyle": {"opacity": 0.35}},
        },
        "series": [
            {
                "type": "lines",
                "coordinateSystem": "cartesian2d",
                "polyline": False,
                "label": {
                    "show": True,
                    "position": "end",
                    "fontSize": 10,
                    "distance": 6,
                },
                "data": items,
            }
        ],
    }


def incident_metrics(
    metrics: pd.DataFrame, started: datetime, ended: datetime | None, slo: float
) -> dict[str, Any]:
    """p99 and error rate around an incident, as two stacked panels."""
    window = [{"xAxis": started}, {"xAxis": ended if ended is not None else "max"}]
    return {
        "useUTC": True,
        "dataset": {"source": metrics},
        "tooltip": {"trigger": "axis"},
        "axisPointer": {"link": [{"xAxisIndex": "all"}]},
        "grid": [
            {"left": 4, "right": 8, "top": 24, "height": "42%", "containLabel": True},
            {"left": 4, "right": 8, "bottom": 4, "height": "30%", "containLabel": True},
        ],
        "xAxis": [
            {**_time_axis(), "gridIndex": 0, "axisLabel": {"show": False}},
            {**_time_axis(), "gridIndex": 1},
        ],
        "yAxis": [
            {
                "type": "value",
                "gridIndex": 0,
                "name": "p99 (ms)",
                "nameTextStyle": {"align": "left"},
                "splitNumber": 3,
            },
            {
                "type": "value",
                "gridIndex": 1,
                "name": "Error rate",
                "nameTextStyle": {"align": "left"},
                "splitNumber": 2,
                "axisLabel": {"formatter": "percent"},
            },
        ],
        "series": [
            {
                "name": "p99",
                "type": "line",
                "showSymbol": False,
                "encode": {"x": "time", "y": "p99"},
                "tooltip": {"valueFormatter": "%,d ms"},
                "markLine": _slo_line(slo, f"SLO {slo:,.0f} ms"),
                "markArea": {
                    "silent": True,
                    "itemStyle": {"color": "rgba(255, 95, 109, 0.10)"},
                    "label": {"position": "top", "fontSize": 11},
                    "data": [[{"name": "Incident", **window[0]}, window[1]]],
                },
            },
            {
                "name": "Error rate",
                "type": "line",
                "showSymbol": False,
                "xAxisIndex": 1,
                "yAxisIndex": 1,
                "areaStyle": {"opacity": 0.15},
                "encode": {"x": "time", "y": "error_rate"},
                "tooltip": {"valueFormatter": "percent"},
            },
        ],
    }
