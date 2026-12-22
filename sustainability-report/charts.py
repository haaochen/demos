"""ECharts option builders for the Verdant report.

The charts carry no hex colors: series take the theme's categorical palette in
order, heatmaps take its sequential ramp, and neutral marks read the theme's
gray for the active appearance.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

import streamlit as st

import data

if TYPE_CHECKING:
    import pandas as pd

Option = dict[str, Any]

FIGURE_HEIGHT = 400
GRID = {"left": 8, "right": 16, "top": 44, "bottom": 8, "containLabel": True}


def _theme_option(name: str) -> Any:
    # ECharts specs can't reference theme tokens, so read the app's own config
    # for the active appearance. st.context.theme.type can lag on a session's
    # first run; the next rerun corrects it.
    mode = st.context.theme.type or "light"
    return st.get_option(f"theme.{mode}.{name}")


def neutral_color() -> str:
    """The theme's gray for the active appearance (sankey hubs, target lines)."""
    return str(_theme_option("grayColor") or "#808080")


def categorical_colors() -> list[str]:
    return list(_theme_option("chartCategoricalColors") or [])


def kt(value: float) -> str:
    if abs(value) >= 1000:
        return f"{value / 1000:,.2f} Mt"
    return f"{value:,.0f} kt"


# =============================================================================
# Emissions
# =============================================================================


def emissions_sunburst(tree: pd.DataFrame) -> Option:
    """Scopes in the inner ring, categories in the outer ring (kt)."""
    nodes = []
    for scope in data.SCOPES:
        rows = tree[tree["scope"] == scope]
        nodes.append(
            {
                "name": scope,
                "value": round(float(rows["kt"].sum()), 1),
                # Scopes 1 and 2 are thin wedges, so the ring shows only the number.
                "label": {"formatter": scope.removeprefix("Scope ")},
                "children": [
                    {"name": name, "value": round(float(value), 1)}
                    for name, value in zip(rows["category"], rows["kt"], strict=True)
                ],
            }
        )
    return {
        "tooltip": {"trigger": "item", "formatter": "{b}: {c} kt"},
        "series": [
            {
                "type": "sunburst",
                "data": nodes,
                "radius": ["14%", "94%"],
                "sort": None,
                "nodeClick": False,
                "selectedMode": "single",
                "emphasis": {"focus": "ancestor"},
                "itemStyle": {"borderWidth": 2},
                "levels": [
                    {},
                    {
                        "r0": "14%",
                        "r": "46%",
                        "label": {"rotate": 0, "fontWeight": 700, "fontSize": 14},
                    },
                    {
                        "r0": "47%",
                        "r": "94%",
                        "itemStyle": {"opacity": 0.78},
                        "label": {
                            "minAngle": 14,
                            "align": "right",
                            "overflow": "truncate",
                            "width": 110,
                        },
                    },
                ],
            }
        ],
    }


def scope_trend(wide: pd.DataFrame, year: int) -> Option:
    """Stacked bars per category with the 2019 total as a reference line."""
    categories = list(wide.columns[1:])
    baseline = float(wide[wide["year"] == str(data.BASELINE_YEAR)][categories].sum(axis=1).iloc[0])
    series: list[Option] = [
        {
            "type": "bar",
            "name": c,
            "stack": "total",
            "barWidth": "56%",
            "encode": {"x": "year", "y": c},
        }
        for c in categories
    ]
    series[0]["markLine"] = {
        "symbol": "none",
        "data": [{"yAxis": round(baseline, 1), "name": "2019 baseline"}],
        "label": {"formatter": "2019 baseline", "position": "insideStartTop"},
    }
    series[-1]["markArea"] = {
        "data": [[{"xAxis": str(year)}, {"xAxis": str(year)}]],
        "label": {"show": False},
    }
    return {
        "legend": {"top": 0, "left": 0, "type": "scroll"},
        "tooltip": {"trigger": "axis", "valueFormatter": "%,.1f kt"},
        "grid": {**GRID, "top": 56},
        "dataset": {"source": wide},
        "xAxis": {"type": "category"},
        "yAxis": {"type": "value", "axisLabel": {"formatter": "{value} kt"}},
        "series": series,
    }


def category_bars(history: pd.DataFrame, scope: str) -> Option:
    """Small history bars for the selected sunburst slice, in its scope's color."""
    palette = categorical_colors()
    slot = data.SCOPES.index(scope)
    color = {"itemStyle": {"color": palette[slot]}} if slot < len(palette) else {}
    return {
        "tooltip": {"trigger": "axis", "valueFormatter": "%,.1f kt"},
        "grid": {"left": 4, "right": 4, "top": 8, "bottom": 4, "containLabel": True},
        "dataset": {"source": history},
        "xAxis": {"type": "category", "axisLabel": {"interval": 1}},
        "yAxis": {"type": "value", "splitNumber": 3},
        "series": [
            {
                "type": "bar",
                "name": "Emissions",
                "encode": {"x": "year", "y": "kt"},
                **color,
                "markPoint": {
                    "symbol": "circle",
                    "symbolSize": 6,
                    "data": [{"type": "max", "name": "Peak"}],
                    "label": {"show": False},
                },
            }
        ],
    }


# =============================================================================
# Energy
# =============================================================================


def energy_mix(wide: pd.DataFrame) -> Option:
    """Stacked areas per source with milestone annotations."""
    series: list[Option] = [
        {
            "type": "line",
            "name": source,
            "stack": "energy",
            "smooth": 0.3,
            "showSymbol": False,
            "lineStyle": {"width": 1},
            "areaStyle": {"opacity": 0.85},
            "emphasis": {"focus": "series"},
            "encode": {"x": "year", "y": source},
        }
        for source in data.SOURCES
    ]
    series[0]["markLine"] = {
        "symbol": "none",
        "data": [
            {"xAxis": y, "label": {"formatter": label}} for y, label in data.MILESTONES.items()
        ],
        "label": {"position": "end", "fontSize": 11},
    }
    return {
        "legend": {"top": 0, "left": 0, "icon": "roundRect"},
        "tooltip": {"trigger": "axis", "valueFormatter": "%,.0f GWh"},
        "grid": {**GRID, "top": 76},
        "dataset": {"source": wide},
        "xAxis": {"type": "category", "boundaryGap": False},
        "yAxis": {"type": "value", "axisLabel": {"formatter": "{value} GWh"}},
        "series": series,
    }


def energy_sankey(energy: pd.DataFrame, uses: pd.DataFrame) -> Option:
    """Sources → sites → uses, sized by GWh. Sources keep their palette colors."""
    gray = neutral_color()
    sites = list(dict.fromkeys(energy["site"]))
    # The theme seeds sankey nodes from the sequential ramp; give each source
    # its categorical slot so it matches the energy-mix chart.
    palette = categorical_colors()
    nodes: list[Option] = [
        {"name": s, "itemStyle": {"color": palette[i]}} if i < len(palette) else {"name": s}
        for i, s in enumerate(data.SOURCES)
    ]
    nodes += [{"name": s, "itemStyle": {"color": gray}} for s in sites]
    nodes += [{"name": u, "itemStyle": {"color": gray, "opacity": 0.7}} for u in data.USES]
    links = [
        {"source": r.source, "target": r.site, "value": round(float(r.gwh), 1)}
        for r in energy.groupby(["source", "site"], as_index=False, sort=False)["gwh"]
        .sum()
        .itertuples()
        if r.gwh > 0.05
    ]
    links += [
        {"source": r.site, "target": r.use, "value": round(float(r.gwh), 1)}
        for r in uses.groupby(["site", "use"], as_index=False, sort=False)["gwh"].sum().itertuples()
        if r.gwh > 0.05
    ]
    return {
        "baseOption": {
            "tooltip": {"trigger": "item", "valueFormatter": "%,.0f GWh"},
            "series": [
                {
                    "type": "sankey",
                    "data": nodes,
                    "links": links,
                    "left": 4,
                    "right": 132,
                    "top": 8,
                    "bottom": 8,
                    "nodeWidth": 12,
                    "nodeGap": 10,
                    "layoutIterations": 64,
                    "emphasis": {"focus": "adjacency"},
                    "lineStyle": {"color": "source", "opacity": 0.35, "curveness": 0.5},
                    "label": {"fontSize": 12},
                }
            ],
        },
        # ECharts media queries: smaller labels and margins on phones.
        "media": [
            {
                "query": {"maxWidth": 520},
                "option": {"series": [{"right": 108, "nodeGap": 7, "label": {"fontSize": 10}}]},
            }
        ],
    }


# =============================================================================
# Grid intensity, sites, pathway
# =============================================================================


def grid_calendar(daily: pd.DataFrame, year: int) -> Option:
    """Daily grid carbon intensity on a calendar, colored by the sequential ramp."""
    lo = float(daily["intensity"].quantile(0.02))
    hi = float(daily["intensity"].quantile(0.98))
    return {
        "tooltip": {"trigger": "item", "formatter": "{@date}: {@intensity} g CO₂e/kWh"},
        "visualMap": {
            "min": round(lo, -1),
            "max": round(hi, -1),
            "calculable": True,
            "orient": "horizontal",
            "left": "center",
            "bottom": 0,
            "itemWidth": 12,
            "itemHeight": 160,
            "text": ["More carbon", "Less carbon"],
            "dimension": "intensity",
        },
        "calendar": {
            "range": str(year),
            "top": 28,
            "left": 36,
            "right": 8,
            "cellSize": ["auto", 13],
            "yearLabel": {"show": False},
            "dayLabel": {
                "firstDay": 1,
                "nameMap": ["S", "M", "T", "W", "T", "F", "S"],
                "fontSize": 10,
            },
            "monthLabel": {"fontSize": 11},
            "splitLine": {"show": False},
            "itemStyle": {"borderWidth": 2},
        },
        "dataset": {"source": daily.assign(intensity=daily["intensity"].round(0))},
        "series": [
            {
                "type": "heatmap",
                "coordinateSystem": "calendar",
                "encode": {"time": "date", "value": "intensity"},
            }
        ],
    }


def site_radar(scores: pd.DataFrame, site: str) -> Option:
    indicators = [{"name": c, "max": 100} for c in scores.columns]
    average = scores.mean().round(0)
    return {
        "legend": {"bottom": 0, "left": "center"},
        "tooltip": {"trigger": "item", "valueFormatter": "%.0f"},
        "radar": {
            "indicator": indicators,
            "radius": "50%",
            "center": ["50%", "48%"],
            "splitNumber": 4,
            "axisName": {"fontSize": 11},
        },
        "series": [
            {
                "type": "radar",
                "symbolSize": 5,
                "data": [
                    {
                        "name": site,
                        "value": scores.loc[site].to_numpy(dtype=float).tolist(),
                        "areaStyle": {"opacity": 0.25},
                    },
                    {
                        "name": "Fleet average",
                        "value": [float(v) for v in average],
                        "lineStyle": {"type": "dashed"},
                        "itemStyle": {"color": neutral_color()},
                    },
                ],
            }
        ],
    }


def pathway(df: pd.DataFrame) -> Option:
    """Reported emissions, a projection fan (50% and 80% ranges), and the target."""
    fan = df.assign(
        **{
            "outer_low": df["p10"],
            "outer_width": df["p90"] - df["p10"],
            "inner_low": df["p25"],
            "inner_width": df["p75"] - df["p25"],
            "High (p90)": df["p90"],
            "Low (p10)": df["p10"],
        }
    )[
        [
            "year",
            "Reported",
            "Median",
            "High (p90)",
            "Low (p10)",
            "Target",
            "outer_low",
            "outer_width",
            "inner_low",
            "inner_width",
        ]
    ]
    band = {
        "type": "line",
        "name": "Projection",
        "stackStrategy": "all",
        "showSymbol": False,
        "tooltip": {"show": False},
        "lineStyle": {"width": 0},
        "emphasis": {"disabled": True},
        "connectNulls": False,
    }
    interim = df.loc[df["year"] == str(data.INTERIM_TARGET_YEAR), "Target"].iloc[0]
    return {
        "legend": {
            "top": 0,
            "left": 0,
            "data": [
                "Reported",
                {"name": "Projection", "icon": "roundRect"},
                "Target pathway",
            ],
        },
        "tooltip": {"trigger": "axis", "valueFormatter": "%,.0f kt"},
        "grid": {**GRID, "top": 56},
        "dataset": {"source": fan},
        "xAxis": {
            "type": "category",
            "boundaryGap": False,
            "axisLabel": {"interval": 2},
        },
        "yAxis": {"type": "value", "axisLabel": {"formatter": "{value} kt"}},
        "series": [
            # First, so "Reported" takes the first palette slot.
            {
                "type": "line",
                "name": "Reported",
                "symbolSize": 6,
                "lineStyle": {"width": 2.5},
                "encode": {"x": "year", "y": "Reported"},
            },
            {**band, "stack": "outer", "encode": {"x": "year", "y": "outer_low"}},
            {
                **band,
                "stack": "outer",
                "encode": {"x": "year", "y": "outer_width"},
                "areaStyle": {"opacity": 0.14},
            },
            {**band, "stack": "inner", "encode": {"x": "year", "y": "inner_low"}},
            {
                **band,
                "stack": "inner",
                "encode": {"x": "year", "y": "inner_width"},
                "areaStyle": {"opacity": 0.22},
            },
            {
                "type": "line",
                "name": "Projection",
                "showSymbol": False,
                "lineStyle": {"width": 2},
                "encode": {
                    "x": "year",
                    "y": "Median",
                    "tooltip": ["High (p90)", "Median", "Low (p10)"],
                },
                "markArea": {
                    "data": [
                        [
                            {
                                "xAxis": str(data.INTERIM_TARGET_YEAR),
                                "name": "Delivery decade",
                            },
                            {"xAxis": str(data.NET_ZERO_YEAR)},
                        ]
                    ],
                    "label": {"position": "top", "fontSize": 11},
                },
            },
            {
                "type": "line",
                "name": "Target pathway",
                "showSymbol": False,
                "lineStyle": {"width": 1.5, "type": "dashed"},
                "itemStyle": {"color": neutral_color()},
                "encode": {"x": "year", "y": "Target"},
                "markPoint": {
                    "symbol": "circle",
                    "symbolSize": 8,
                    "data": [
                        {
                            "coord": [
                                str(data.INTERIM_TARGET_YEAR),
                                round(float(interim), 1),
                            ],
                            "name": "−42% by 2030",
                            "label": {
                                "formatter": "−42% by 2030",
                                "position": "right",
                                "fontSize": 11,
                            },
                        },
                        {
                            "coord": [str(data.NET_ZERO_YEAR), 0],
                            "name": "Net zero",
                            "label": {
                                "formatter": "Net zero",
                                "position": "left",
                                "fontSize": 11,
                            },
                        },
                    ],
                },
            },
        ],
    }
