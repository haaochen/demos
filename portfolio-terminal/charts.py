"""ECharts options for the Meridian terminal.

Series take the theme's categorical palette in order. Up/down and diverging
colors come from ``theme.chartDivergingColors``, which ECharts doesn't read on
its own, so the builders read it once from the config.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

import streamlit as st

if TYPE_CHECKING:
    import pandas as pd

Option = dict[str, Any]

# ECharts labels a day-level time tick with only the day number ("17", "2"),
# so short windows never name the month. Name it on every level.
TIME_LABELS = {
    "year": "{yyyy}",
    "month": "{MMM}",
    "day": "{MMM} {d}",
}

# The theme's up/down pair (blue/orange in this app's config). Candlesticks and
# st.metric deltas use it on their own; these copies color the volume bars, the
# drawdown, the active-weight bars, and the positions table.
UP = str(st.get_option("theme.greenColor") or "#4D90D8")
DOWN = str(st.get_option("theme.redColor") or "#F07D3A")
# A treemap maps colors itself rather than through a visualMap, so it takes
# the diverging palette from the config.
_DIVERGING: list[str] = list(st.get_option("theme.chartDivergingColors") or [])


def arrow(value: float, digits: int = 2, unit: str = "%") -> str:
    """A signed change with a direction arrow, so it never relies on color."""
    symbol = "▲" if value > 0 else "▼" if value < 0 else "■"
    return f"{symbol} {value:+.{digits}f}{unit}"


def money(value: float) -> str:
    """Compact dollars: $2.41B, $27.4M, $812K."""
    sign = "-" if value < 0 else ""
    value = abs(value)
    for unit, size in (("B", 1e9), ("M", 1e6), ("K", 1e3)):
        if value >= size:
            return f"{sign}${value / size:.2f}{unit}"
    return f"{sign}${value:,.0f}"


def candlestick(df: pd.DataFrame, ticker: str) -> Option:
    """Candles with 20/50-day averages over a volume panel, one shared zoom.

    The price and volume panels are two grids with their own y-axes, not two
    scales on one plot.
    """
    last = float(df["close"].iloc[-1])
    return {
        "dataset": {"source": df},
        "legend": {"top": 0, "left": 0, "data": ["MA 20", "MA 50"]},
        "tooltip": {
            "trigger": "axis",
            "axisPointer": {"type": "cross"},
            "valueFormatter": "%,.2f",
        },
        "axisPointer": {"link": [{"xAxisIndex": "all"}]},
        "grid": [
            {"left": 8, "right": 64, "top": 30, "bottom": "34%"},
            {"left": 8, "right": 64, "top": "71%", "bottom": 36},
        ],
        "xAxis": [
            {
                "type": "category",
                "gridIndex": 0,
                "boundaryGap": True,
                "axisLabel": {"show": False},
                "axisTick": {"show": False},
            },
            {
                "type": "category",
                "gridIndex": 1,
                "boundaryGap": True,
                "axisTick": {"show": False},
            },
        ],
        "yAxis": [
            {
                "scale": True,
                "gridIndex": 0,
                "position": "right",
                "splitNumber": 4,
            },
            {
                "gridIndex": 1,
                "position": "right",
                "splitNumber": 2,
                "axisLabel": {"formatter": "compact"},
            },
        ],
        "dataZoom": [
            {"type": "inside", "xAxisIndex": [0, 1]},
            {
                "type": "slider",
                "xAxisIndex": [0, 1],
                "bottom": 4,
                "height": 16,
                "showDetail": False,
            },
        ],
        "series": [
            {
                "type": "candlestick",
                "name": ticker,
                "encode": {"x": "date", "y": ["open", "close", "low", "high"]},
                # Up candles are hollow and down candles filled, so direction
                # reads without color too. Borders and down fills take the
                # theme's green and red.
                "itemStyle": {"color": "rgba(0, 0, 0, 0)"},
                "markLine": {
                    "symbol": "none",
                    "data": [{"yAxis": round(last, 2), "name": "Last"}],
                    "label": {"position": "end", "formatter": "{c}"},
                },
            },
            {
                "type": "line",
                "name": "MA 20",
                "encode": {"x": "date", "y": "MA 20"},
                "showSymbol": False,
                "lineStyle": {"width": 1.25},
            },
            {
                "type": "line",
                "name": "MA 50",
                "encode": {"x": "date", "y": "MA 50"},
                "showSymbol": False,
                "lineStyle": {"width": 1.25},
            },
            *(
                {
                    "type": "bar",
                    "name": name,
                    "xAxisIndex": 1,
                    "yAxisIndex": 1,
                    "encode": {"x": "date", "y": name},
                    "itemStyle": {"color": color, "borderRadius": 0, "opacity": 0.55},
                    "barGap": "-100%",
                    "tooltip": {"valueFormatter": "compact"},
                }
                for name, color in (("Volume up", UP), ("Volume down", DOWN))
            ),
        ],
    }


def holdings_treemap(table: pd.DataFrame, selected: str | None) -> Option:
    """Holdings sized by weight, grouped by sector, colored by today's move."""
    sectors = []
    for sector, rows in table.groupby("sector", sort=False):
        children = [
            {
                "name": ticker,
                "value": [round(float(weight) * 100, 2), round(float(day), 2)],
                "label": {"formatter": f"{{b}}\n{arrow(float(day))}"},
                "tooltip": {
                    "formatter": (
                        f"{ticker} · {name}<br/>"
                        f"Weight {float(weight):.1%} · Day {arrow(float(day))}"
                    )
                },
                "selected": ticker == selected,
            }
            for ticker, name, weight, day in zip(
                rows["ticker"],
                rows["name"],
                rows["weight"],
                rows["day_pct"],
                strict=True,
            )
        ]
        weight = float(rows["weight"].sum() * 100)
        day = float((rows["weight"] * rows["day_pct"]).sum() / rows["weight"].sum())
        sectors.append(
            {
                "name": sector,
                "value": [round(weight, 2), round(day, 2)],
                "children": children,
                "tooltip": {
                    "formatter": f"{sector}<br/>Weight {weight:.1f}% · Day {arrow(day)}"
                },
            }
        )
    return {
        "tooltip": {},
        "series": [
            {
                "type": "treemap",
                "name": "Holdings",
                "data": sectors,
                "roam": False,
                "nodeClick": False,
                "breadcrumb": {"show": False},
                "selectedMode": "single",
                "visualDimension": 1,
                "visualMin": -3,
                "visualMax": 3,
                "color": _DIVERGING or [DOWN, "#4A4F59", UP],
                "colorMappingBy": "value",
                "top": 0,
                "left": 0,
                "right": 0,
                "bottom": 0,
                "upperLabel": {"show": True, "height": 18, "fontSize": 10},
                "label": {"fontSize": 11, "lineHeight": 14},
                "select": {"label": {"fontWeight": "bold"}},
                "levels": [
                    # The hidden root: no header for "Holdings" itself.
                    {
                        "itemStyle": {"gapWidth": 2, "borderWidth": 0},
                        "upperLabel": {"show": False},
                    },
                    {
                        "itemStyle": {"gapWidth": 1, "borderWidth": 1},
                        "upperLabel": {"show": True},
                    },
                    {"itemStyle": {"gapWidth": 1}},
                ],
            }
        ],
    }


def treemap_node_names(option: Option) -> list[str]:
    """Node names in the order of the treemap's selection ``data_indices``.

    The indices number the nodes depth-first (each sector before its holdings),
    starting at 0 with the first sector.
    """
    names: list[str] = []

    def visit(nodes: list[Option]) -> None:
        for node in nodes:
            names.append(node["name"])
            visit(node.get("children", []))

    visit(option["series"][0]["data"])
    return names


def performance(df: pd.DataFrame) -> Option:
    """Fund vs. benchmark indexed to 100, over the fund's drawdown.

    Two stacked grids with their own y-axes and one shared zoom, not two
    scales on one plot. ``df`` has date, the two indexed series, and Drawdown.
    """
    fund, bench = df.columns[1], df.columns[2]
    return {
        "dataset": {"source": df},
        "legend": {"top": 0, "left": 0, "data": [fund, bench, "Drawdown"]},
        "tooltip": {"trigger": "axis", "valueFormatter": "%.1f"},
        "axisPointer": {"link": [{"xAxisIndex": "all"}]},
        "grid": [
            {"left": 8, "right": 44, "top": 30, "bottom": "36%"},
            {"left": 8, "right": 44, "top": "69%", "bottom": 24},
        ],
        "xAxis": [
            {"type": "time", "gridIndex": 0, "axisLabel": {"show": False}},
            {"type": "time", "gridIndex": 1, "axisLabel": {"formatter": TIME_LABELS}},
        ],
        "yAxis": [
            {"scale": True, "gridIndex": 0, "position": "right", "splitNumber": 3},
            {
                "gridIndex": 1,
                "max": 0,
                "position": "right",
                "splitNumber": 2,
                "axisLabel": {"formatter": "%.0f%%"},
            },
        ],
        "dataZoom": [{"type": "inside", "xAxisIndex": [0, 1]}],
        "series": [
            {
                "type": "line",
                "name": fund,
                "encode": {"x": "date", "y": fund},
                "showSymbol": False,
                "areaStyle": {"opacity": 0.08},
                "markLine": {
                    "symbol": "none",
                    "data": [{"yAxis": 100}],
                    "label": {"show": False},
                },
            },
            {
                "type": "line",
                "name": bench,
                "encode": {"x": "date", "y": bench},
                "showSymbol": False,
                "lineStyle": {"width": 1.25},
            },
            {
                "type": "line",
                "name": "Drawdown",
                "xAxisIndex": 1,
                "yAxisIndex": 1,
                "encode": {"x": "date", "y": "Drawdown"},
                "showSymbol": False,
                "itemStyle": {"color": DOWN},
                "lineStyle": {"width": 1},
                "areaStyle": {"opacity": 0.25},
                "tooltip": {"valueFormatter": "%.1f%%"},
            },
        ],
    }


def correlation_heatmap(df: pd.DataFrame) -> Option:
    """Pairwise 90-day correlations of the largest holdings."""
    tickers = list(dict.fromkeys(df["x"]))
    return {
        "dataset": {"source": df},
        "tooltip": {"formatter": "{@x} × {@y}: {@correlation}"},
        "grid": {"left": 4, "right": 4, "top": 4, "bottom": 44},
        "xAxis": {
            "type": "category",
            "data": tickers,
            "axisLabel": {"fontSize": 10, "interval": 0, "rotate": 0},
            "axisTick": {"show": False},
            "splitArea": {"show": False},
        },
        "yAxis": {
            "type": "category",
            "data": tickers,
            "inverse": True,
            "position": "right",
            "axisLabel": {"fontSize": 10, "interval": 0},
            "axisTick": {"show": False},
        },
        "visualMap": {
            "min": -1,
            "max": 1,
            "dimension": "correlation",
            "orient": "horizontal",
            "left": "center",
            "bottom": 0,
            "itemWidth": 10,
            "itemHeight": 140,
            "text": ["+1", "−1"],
            "calculable": False,
            # Centered on zero with no colors of its own, so the theme uses
            # chartDivergingColors.
        },
        "series": [
            {
                "type": "heatmap",
                "name": "Correlation",
                "encode": {"x": "x", "y": "y"},
                "label": {"show": True, "fontSize": 9, "formatter": "{@correlation}"},
            }
        ],
    }


def sector_active(df: pd.DataFrame) -> Option:
    """Active weight per sector as diverging bars: right is overweight."""
    data = df.assign(
        Overweight=df["active"].where(df["active"] >= 0),
        Underweight=df["active"].where(df["active"] < 0),
    )

    def bars(name: str, color: str, position: str) -> Option:
        return {
            "type": "bar",
            "name": name,
            "stack": "active",
            "encode": {
                "x": name,
                "y": "sector",
                "tooltip": ["fund", "benchmark", "active"],
            },
            "itemStyle": {"color": color},
            "barWidth": "58%",
            "label": {
                "show": True,
                "position": position,
                "formatter": "%+.1f",
                "fontSize": 10,
            },
        }

    return {
        "dataset": {"source": data},
        "legend": {"top": 0, "left": 0},
        "tooltip": {"trigger": "axis", "axisPointer": {"type": "shadow"}},
        "grid": {"left": 8, "right": 8, "top": 26, "bottom": 4},
        "xAxis": {
            "type": "value",
            "axisLabel": {"formatter": "%+.0f"},
            "splitNumber": 4,
        },
        "yAxis": {
            "type": "category",
            "axisTick": {"show": False},
            "axisLabel": {"fontSize": 10},
        },
        "series": [
            bars("Underweight", DOWN, "left"),
            bars("Overweight", UP, "right"),
        ],
    }


def price_line(close: pd.Series) -> Option:
    """Last 90 days of closes for the details drawer."""
    df = close.iloc[-90:].rename("Close").reset_index()
    df.columns = ["date", "Close"]
    return {
        "dataset": {"source": df},
        "tooltip": {"trigger": "axis", "valueFormatter": "%,.2f"},
        "grid": {"left": 8, "right": 48, "top": 8, "bottom": 24},
        "xAxis": {"type": "time", "axisLabel": {"formatter": TIME_LABELS}},
        "yAxis": {"scale": True, "position": "right", "splitNumber": 3},
        "series": [
            {
                "type": "line",
                "name": "Close",
                "encode": {"x": "date", "y": "Close"},
                "showSymbol": False,
                "areaStyle": {"opacity": 0.1},
            }
        ],
    }
