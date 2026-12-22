"""ECharts option builders for the Lumen product analytics app.

The options carry no hex colors of their own. Single-series charts take the
theme's first categorical color, ramps take ``chartSequentialColors`` through a
``visualMap`` without ``inRange`` colors, and the few role colors (platform
colors, gray context lines, the surface for gaps between marks) come from the
active theme through ``components.Theme``.

Platforms keep one color each on every chart, whatever the platform filter
leaves, so their series set their color from ``Theme.platform`` instead of
taking palette slots by position.

Grids keep at least 14px on the left: with the theme's web font, ``containLabel``
leaves the longest category label a few pixels short, and its first letter would
be cut off at the chart's edge.
"""

from __future__ import annotations

import math
from typing import TYPE_CHECKING, Any

import pandas as pd

import data

if TYPE_CHECKING:
    from datetime import date

    from components import Theme

Option = dict[str, Any]

SHAPES = ["circle", "diamond", "triangle", "rect", "roundRect"]
# ECharts' time axis labels its ticks with bare day numbers and its default
# overlap handling hides the month names, so spell out the month on each tick.
TIME_LABEL = {"formatter": "{MMM} {d}"}


def compact(n: float) -> str:
    if abs(n) >= 1_000_000:
        return f"{n / 1_000_000:.1f}M"
    if abs(n) >= 10_000:
        return f"{n / 1_000:.0f}k"
    if abs(n) >= 1_000:
        return f"{n / 1_000:.1f}k"
    return f"{n:,.0f}"


def _legend(**extra: Any) -> Option:
    return {"top": 0, "left": 0, "icon": "roundRect", "itemWidth": 12, **extra}


def with_alpha(hex_color: str, alpha: float) -> str:
    """``#RRGGBB`` as an ``rgba()`` string with the given opacity."""
    red, green, blue = (int(hex_color.lstrip("#")[i : i + 2], 16) for i in (0, 2, 4))
    return f"rgba({red}, {green}, {blue}, {alpha})"


def _nice_max(value: float, step: float) -> float:
    return math.ceil(value / step) * step


def _platform_series(theme: Theme, platform: str, **series: Any) -> Option:
    color = theme.platform(platform)
    return {
        "name": platform,
        "itemStyle": {"color": color},
        "lineStyle": {"color": color},
        **series,
    }


# =============================================================================
# Overview
# =============================================================================


def active_users(wide: pd.DataFrame, theme: Theme) -> Option:
    """Stacked daily active users per platform with a date-range brush."""
    platforms = [c for c in wide.columns if c != "date"]
    series: list[Option] = [
        _platform_series(
            theme,
            platform,
            type="line",
            stack="users",
            showSymbol=False,
            smooth=0.2,
            areaStyle={"opacity": 0.22, "color": theme.platform(platform)},
            emphasis={"focus": "series"},
            encode={"x": "date", "y": platform},
        )
        for platform in platforms
    ]
    if pd.Timestamp(data.REDESIGN) >= wide["date"].min():
        series[0]["markLine"] = {
            "symbol": "none",
            "lineStyle": {"color": theme.text, "opacity": 0.55},
            "data": [{"xAxis": data.REDESIGN.isoformat(), "name": "Onboarding redesign"}],
            "label": {"formatter": "{b}", "position": "end", "color": theme.text},
        }
    return {
        "legend": _legend(),
        "tooltip": {"trigger": "axis", "valueFormatter": "%,d"},
        "toolbox": {
            "right": 36,
            "top": -4,
            "itemSize": 14,
            "feature": {
                "brush": {
                    "type": ["lineX", "clear"],
                    "title": {"lineX": "Select a date range", "clear": "Clear selection"},
                }
            },
        },
        "brush": {
            "xAxisIndex": "all",
            "brushType": "lineX",
            "brushMode": "single",
            "throttleType": "debounce",
            "throttleDelay": 250,
        },
        "grid": {"top": 44, "left": 8, "right": 12, "bottom": 4, "containLabel": True},
        "dataset": {"source": wide},
        "xAxis": {"type": "time", "axisLabel": TIME_LABEL},
        "yAxis": {"type": "value", "axisLabel": {"formatter": "compact"}},
        "series": series,
    }


def brushed_range(event: Any, wide: pd.DataFrame) -> tuple[date, date] | None:
    """The dates under the brush, or ``None`` when nothing is brushed.

    ECharts doesn't report brushed points for line series, so this reads the
    brushed time range (epoch milliseconds) from ``areas`` instead.
    """
    areas = [a for a in event.selection.areas if a["brush_type"] == "lineX"]
    if not areas:
        return None
    start_ms, end_ms = areas[0]["coord_range"]
    dates = wide["date"]
    inside = dates[
        (dates >= pd.to_datetime(start_ms, unit="ms").normalize())
        & (dates <= pd.to_datetime(end_ms, unit="ms"))
    ]
    if inside.empty:
        return None
    return inside.min().date(), inside.max().date()


def breakdown(by_plan: pd.DataFrame, theme: Theme) -> Option:
    """Average DAU per plan, stacked by platform."""
    platforms = [c for c in by_plan.columns if c != "plan"]
    return {
        "legend": _legend(),
        "tooltip": {
            "trigger": "axis",
            "axisPointer": {"type": "shadow"},
            "valueFormatter": "%,d",
        },
        "grid": {"top": 36, "left": 14, "right": 16, "bottom": 0, "containLabel": True},
        "dataset": {"source": by_plan},
        "yAxis": {"type": "category", "inverse": True, "axisTick": {"show": False}},
        "xAxis": {"type": "value", "axisLabel": {"formatter": "compact"}},
        "series": [
            _platform_series(
                theme,
                platform,
                type="bar",
                stack="platform",
                barWidth="56%",
                # A transparent border separates the wide stacked segments in
                # both modes.
                itemStyle={
                    "color": theme.platform(platform),
                    "borderWidth": 1,
                    "borderColor": "transparent",
                },
                encode={"y": "plan", "x": platform},
            )
            for platform in platforms
        ],
    }


def north_star(weekly: pd.DataFrame, goal: float) -> Option:
    low = float(weekly["collab_docs"].min())
    return {
        "tooltip": {"trigger": "axis", "valueFormatter": "%,d docs"},
        "grid": {"top": 20, "left": 14, "right": 44, "bottom": 0, "containLabel": True},
        "dataset": {"source": weekly},
        "xAxis": {"type": "category", "boundaryGap": False, "axisTick": {"show": False}},
        "yAxis": {
            "type": "value",
            "axisLabel": {"formatter": "compact"},
            "min": _nice_max(low * 0.9, 5_000) - 5_000,
            # The goal line sits above the data, so keep it on the chart.
            "max": _nice_max(goal * 1.04, 5_000),
        },
        "series": [
            {
                "type": "line",
                "name": "Collaborative docs",
                "smooth": 0.25,
                "showSymbol": False,
                "lineStyle": {"width": 2.5},
                "areaStyle": {"opacity": 0.16},
                "encode": {"x": "week", "y": "collab_docs"},
                "endLabel": {"show": True, "formatter": "compact", "fontWeight": 600},
                "markLine": {
                    "symbol": "none",
                    "data": [{"yAxis": goal, "name": f"Q4 goal · {compact(goal)}"}],
                    "label": {"formatter": "{b}", "position": "insideStartTop"},
                },
            }
        ],
    }


def signups_by_country(by_country: pd.DataFrame) -> Option:
    return {
        "tooltip": {
            "trigger": "axis",
            "axisPointer": {"type": "shadow"},
            "valueFormatter": "%,d signups",
        },
        "grid": {"top": 4, "left": 14, "right": 40, "bottom": 0, "containLabel": True},
        "dataset": {"source": by_country},
        "yAxis": {"type": "category", "inverse": True, "axisTick": {"show": False}},
        "xAxis": {"type": "value", "show": False},
        "series": [
            {
                "type": "bar",
                "name": "Signups",
                "barWidth": "58%",
                "encode": {"y": "country", "x": "signups"},
                "label": {"show": True, "position": "right", "formatter": "compact"},
            }
        ],
    }


# =============================================================================
# Funnels
# =============================================================================


def funnel(totals: pd.DataFrame) -> Option:
    """The activation funnel on an ordinal ramp, labeled beside each step."""
    source = totals.assign(
        label=[
            f"{step}\n{compact(users)}" + ("" if i == 0 else f" · {rate:.0%} of previous")
            for i, (step, users, rate) in enumerate(
                zip(totals["step"], totals["users"], totals["from_previous"], strict=True)
            )
        ],
        # Later steps get lighter ramp colors; none gets the near-background end.
        rank=list(range(len(totals), 0, -1)),
    )[["step", "users", "label", "rank"]]
    return {
        "tooltip": {"trigger": "item", "formatter": "{@label}"},
        "visualMap": {
            "show": False,
            "dimension": "rank",
            "min": -1,
            "max": len(totals) + 1,
        },
        "dataset": {"source": source},
        "series": [
            {
                "type": "funnel",
                "name": "Activation funnel",
                "sort": "none",
                "left": 14,
                "width": "58%",
                "top": 8,
                "bottom": 8,
                "minSize": "14%",
                "gap": 4,
                "selectedMode": "single",
                "encode": {"itemName": "step", "value": "users"},
                "label": {
                    "show": True,
                    "position": "right",
                    "formatter": "{@label}",
                    "lineHeight": 18,
                },
                "labelLine": {"show": True, "length": 18},
                "itemStyle": {"borderWidth": 0, "borderRadius": 6},
                "emphasis": {"label": {"fontWeight": 600}},
            }
        ],
    }


def platform_steps(steps: pd.Series) -> Option:
    """Share of signups reaching each later step on one platform."""
    share = (steps.iloc[1:] / steps.iloc[0]).to_numpy()
    source = pd.DataFrame(
        {
            "step": data.FUNNEL_STEPS[1:],
            "share": share,
            "label": [f"{s:.0%}" if s >= 0.1 else f"{s:.1%}" for s in share],
        }
    )
    return {
        "tooltip": {
            "trigger": "axis",
            "axisPointer": {"type": "shadow"},
            "valueFormatter": "percent",
        },
        "grid": {"top": 0, "left": 14, "right": 40, "bottom": 0, "containLabel": True},
        "dataset": {"source": source},
        "yAxis": {
            "type": "category",
            "inverse": True,
            "axisTick": {"show": False},
            "axisLine": {"show": False},
        },
        "xAxis": {"type": "value", "show": False, "max": 1},
        "series": [
            {
                "type": "bar",
                "name": "Reached step",
                "barWidth": "62%",
                "showBackground": True,
                "backgroundStyle": {"opacity": 0.06},
                "encode": {"y": "step", "x": "share", "tooltip": ["share"]},
                "label": {"show": True, "position": "right", "formatter": "{@label}"},
            }
        ],
    }


def time_to_convert(by_day: pd.DataFrame, median_day: int, theme: Theme) -> Option:
    platforms = [c for c in by_day.columns if c != "day"]
    series: list[Option] = [
        _platform_series(
            theme,
            platform,
            type="bar",
            stack="conversions",
            barCategoryGap="18%",
            encode={"x": "day", "y": platform},
        )
        for platform in platforms
    ]
    # The series' own color carries over to its marks, so set neutral ones.
    series[0]["markLine"] = {
        "symbol": "none",
        "lineStyle": {"color": theme.text, "opacity": 0.55},
        "data": [{"xAxis": str(median_day), "name": f"Median: day {median_day}"}],
        "label": {"formatter": "{b}", "position": "end", "color": theme.text},
    }
    series[0]["markArea"] = {
        "itemStyle": {"color": with_alpha(theme.gray, 0.12)},
        "data": [[{"xAxis": "0", "name": "14-day trial"}, {"xAxis": "14"}]],
        "label": {"position": "insideTop", "color": theme.text},
    }
    return {
        "legend": _legend(),
        "tooltip": {
            "trigger": "axis",
            "axisPointer": {"type": "shadow"},
            "valueFormatter": "%,d upgrades",
        },
        "grid": {"top": 44, "left": 14, "right": 12, "bottom": 30, "containLabel": True},
        "dataset": {"source": by_day.astype({"day": str})},
        "xAxis": {
            "type": "category",
            "name": "Days from signup",
            "nameLocation": "middle",
            "nameGap": 28,
        },
        "yAxis": {"type": "value", "axisLabel": {"formatter": "compact"}},
        "series": series,
    }


def weekly_conversion(weekly: pd.DataFrame, theme: Theme) -> Option:
    platforms = [c for c in weekly.columns if c != "week"]
    return {
        "legend": _legend(),
        "tooltip": {"trigger": "axis", "valueFormatter": "percent"},
        "grid": {"top": 44, "left": 14, "right": 16, "bottom": 18, "containLabel": True},
        "dataset": {"source": weekly},
        "xAxis": {"type": "time", "axisLabel": TIME_LABEL},
        "yAxis": {"type": "value", "axisLabel": {"formatter": "percent"}},
        "series": [
            _platform_series(
                theme,
                platform,
                type="line",
                showSymbol=False,
                smooth=0.25,
                encode={"x": "week", "y": platform},
            )
            for platform in platforms
        ],
    }


def drop_off(reasons: pd.DataFrame) -> Option:
    return {
        "tooltip": {
            "trigger": "axis",
            "axisPointer": {"type": "shadow"},
            "valueFormatter": "%,d users",
        },
        "grid": {"top": 0, "left": 14, "right": 48, "bottom": 0, "containLabel": True},
        "dataset": {"source": reasons},
        "yAxis": {"type": "category", "inverse": True, "axisTick": {"show": False}},
        "xAxis": {"type": "value", "show": False},
        "series": [
            {
                "type": "bar",
                "name": "Users lost",
                "barWidth": "58%",
                "encode": {"y": "reason", "x": "users"},
                "label": {"show": True, "position": "right", "formatter": "compact"},
            }
        ],
    }


# =============================================================================
# Retention
# =============================================================================


def cohort_heatmap(table: pd.DataFrame, *, show_users: bool) -> Option:
    value = "users" if show_users else "rate"
    weeks = [f"W{w}" for w in range(int(table["week"].max()) + 1)]
    cohorts = list(dict.fromkeys(table.sort_values("cohort")["cohort_label"]))
    # Week 0 is always 100%, so the ramp spans the later weeks only.
    later = table[table["week"] > 0][value]
    series: Option = {
        "type": "heatmap",
        "name": "Retention",
        "selectedMode": "single",
        "encode": {
            "x": "week_label",
            "y": "cohort_label",
            "value": value,
            "tooltip": [value],
        },
        "label": {"show": True, "formatter": "{@label}", "fontSize": 11},
        # The theme draws the cell gaps in the page color; this widens them.
        "itemStyle": {"borderWidth": 2, "borderRadius": 4},
    }
    # Heatmap items are named after their y category, so ECharts outlines the
    # clicked cohort's whole row as selected.
    source = table.assign(
        label=table["users"].map(compact) if show_users else table["rate"].map(lambda r: f"{r:.0%}")
    )[["cohort_label", "week_label", "rate", "users", "size", "label"]]
    return {
        "tooltip": {
            "trigger": "item",
            "formatter": "Cohort of {@cohort_label}, {@week_label}<br/>{@label} retained",
        },
        "grid": {"top": 8, "left": 14, "right": 8, "bottom": 56, "containLabel": True},
        "dataset": {"source": source},
        "xAxis": {
            "type": "category",
            "data": weeks,
            "position": "top",
            "splitArea": {"show": False},
            "axisTick": {"show": False},
            "axisLine": {"show": False},
        },
        "yAxis": {
            "type": "category",
            "data": cohorts,
            "inverse": True,
            "axisTick": {"show": False},
            "axisLine": {"show": False},
        },
        "visualMap": {
            "min": float(later.min()) if len(later) else 0,
            "max": float(later.max()) if len(later) else 1,
            "calculable": False,
            "orient": "horizontal",
            "left": "center",
            "bottom": 4,
            "itemHeight": 160,
            "itemWidth": 10,
            "text": ["More retained", "Fewer"],
            "dimension": value,
        },
        "series": [series],
    }


def retention_curves(
    table: pd.DataFrame, *, selected: str | None, show_users: bool, theme: Theme
) -> Option:
    value = "users" if show_users else "rate"
    wide = table.pivot_table(index="week", columns="cohort_label", values=value)
    order = list(dict.fromkeys(table.sort_values("cohort")["cohort_label"]))
    wide = wide.reindex(columns=order)
    wide["Average"] = wide.mean(axis=1)
    wide = wide.reset_index()
    wide["week"] = "W" + wide["week"].astype(str)
    # Series take palette slots by position, so the highlighted lines come
    # first and the gray context lines set their own color.
    series: list[Option] = [
        {
            "type": "line",
            "name": "Average",
            "showSymbol": False,
            "z": 3,
            "lineStyle": {"width": 2.5},
            "endLabel": {"show": True, "formatter": "Average"},
            "encode": {"x": "week", "y": "Average"},
        }
    ]
    if selected is not None:
        series.append(
            {
                "type": "line",
                "name": f"Cohort of {selected}",
                "symbolSize": 7,
                "z": 4,
                "lineStyle": {"width": 3},
                "endLabel": {"show": True, "formatter": selected, "fontWeight": 600},
                "encode": {"x": "week", "y": selected},
            }
        )
    series += [
        {
            "type": "line",
            "name": cohort,
            "showSymbol": False,
            "silent": True,
            "z": 1,
            "lineStyle": {"width": 1, "color": theme.gray, "opacity": 0.4},
            "itemStyle": {"color": theme.gray},
            "tooltip": {"show": False},
            "encode": {"x": "week", "y": cohort},
        }
        for cohort in order
        if cohort != selected
    ]
    return {
        "tooltip": {
            "trigger": "axis",
            "valueFormatter": "compact" if show_users else "percent",
        },
        "grid": {"top": 16, "left": 14, "right": 72, "bottom": 0, "containLabel": True},
        "dataset": {"source": wide},
        "xAxis": {"type": "category", "boundaryGap": False},
        "yAxis": {
            "type": "value",
            "axisLabel": {"formatter": "compact" if show_users else "percent"},
        },
        "series": series,
    }


# =============================================================================
# Features
# =============================================================================


def feature_map(summary: pd.DataFrame, theme: Theme) -> Option:
    """Adoption against engagement, bubbles sized by weekly users."""
    labeled = set(summary.nlargest(5, "users")["feature"]) | set(
        summary.nlargest(2, "change")["feature"]
    )
    source = summary.assign(
        label=[name if name in labeled else "" for name in summary["feature"]],
        Adoption=summary["adoption"].map(lambda a: f"{a:.0%}"),
        **{
            "Uses per user": summary["engagement"].map(lambda e: f"{e:.1f} per week"),
            "Weekly users": summary["users"].map(compact),
        },
    )[
        [
            "feature",
            "area",
            "adoption",
            "engagement",
            "users",
            "label",
            "Adoption",
            "Uses per user",
            "Weekly users",
        ]
    ]
    x_median = float(summary["adoption"].median())
    y_median = float(summary["engagement"].median())
    x_max = min(_nice_max(float(summary["adoption"].max()) * 1.1, 0.1), 1.0)
    y_max = _nice_max(float(summary["engagement"].max()) * 1.1, 5)
    datasets: list[Option] = [{"source": source}] + [
        {"transform": {"type": "filter", "config": {"dimension": "area", "=": area}}}
        for area in data.FEATURE_TAGS
    ]
    series: list[Option] = [
        {
            "type": "scatter",
            "name": area,
            "datasetIndex": i + 1,
            "symbol": SHAPES[i],
            "selectedMode": "single",
            "encode": {
                "x": "adoption",
                "y": "engagement",
                "itemName": "feature",
                "tooltip": ["Adoption", "Uses per user", "Weekly users"],
            },
            "itemStyle": {"opacity": 0.88, "borderWidth": 2, "borderColor": theme.surface},
            "label": {
                "show": True,
                "formatter": "{@label}",
                "position": "bottom",
                "distance": 6,
                "fontSize": 11,
            },
            "labelLayout": {"hideOverlap": True},
            "emphasis": {"focus": "series", "label": {"show": True, "formatter": "{@feature}"}},
        }
        for i, area in enumerate(data.FEATURE_TAGS)
    ]
    quadrant_label = {"fontSize": 11, "fontWeight": 600, "color": theme.gray}
    series[0]["markLine"] = {
        "symbol": "none",
        "silent": True,
        "label": {"show": False},
        "data": [{"xAxis": x_median}, {"yAxis": y_median}],
    }
    series[0]["markArea"] = {
        "silent": True,
        "itemStyle": {"opacity": 0},
        "data": [
            [
                {
                    "name": "Core habits",
                    "coord": [x_median, y_max],
                    "label": {**quadrant_label, "position": "insideTopRight"},
                },
                {"coord": [x_max, y_median]},
            ],
            [
                {
                    "name": "Power-user niche",
                    "coord": [0, y_max],
                    "label": {**quadrant_label, "position": "insideTopLeft"},
                },
                {"coord": [x_median, y_median]},
            ],
            [
                {
                    "name": "Broad but shallow",
                    "coord": [x_median, y_median],
                    "label": {**quadrant_label, "position": "insideBottomRight"},
                },
                {"coord": [x_max, 0]},
            ],
            [
                {
                    "name": "Needs a push",
                    "coord": [0, y_median],
                    "label": {**quadrant_label, "position": "insideBottomLeft"},
                },
                {"coord": [x_median, 0]},
            ],
        ],
    }
    return {
        "legend": _legend(),
        "tooltip": {"trigger": "item"},
        "grid": {"top": 40, "left": 30, "right": 24, "bottom": 28, "containLabel": True},
        "dataset": datasets,
        "visualMap": {
            "show": False,
            "dimension": "users",
            "min": float(summary["users"].min()),
            "max": float(summary["users"].max()),
            "inRange": {"symbolSize": [12, 52]},
        },
        "xAxis": {
            "type": "value",
            "name": "Adoption (share of weekly active users)",
            "nameLocation": "middle",
            "nameGap": 28,
            "max": x_max,
            "axisLabel": {"formatter": "percent"},
            "splitLine": {"show": False},
        },
        "yAxis": {
            "type": "value",
            "name": "Uses per user per week",
            "nameLocation": "middle",
            "nameGap": 28,
            "max": y_max,
            "splitLine": {"show": False},
        },
        "series": series,
    }


def feature_weekly(weekly: pd.DataFrame, theme: Theme) -> Option:
    platforms = [c for c in weekly.columns if c != "week"]
    return {
        "legend": _legend(),
        "tooltip": {
            "trigger": "axis",
            "axisPointer": {"type": "shadow"},
            "valueFormatter": "%,d users",
        },
        "grid": {"top": 36, "left": 14, "right": 8, "bottom": 0, "containLabel": True},
        "dataset": {"source": weekly},
        "xAxis": {"type": "category", "axisTick": {"show": False}},
        "yAxis": {"type": "value", "axisLabel": {"formatter": "compact"}},
        "series": [
            _platform_series(
                theme,
                p,
                type="bar",
                stack="users",
                barWidth="52%",
                encode={"x": "week", "y": p},
            )
            for p in platforms
        ],
    }


def feature_by_plan(by_plan: pd.DataFrame) -> Option:
    source = by_plan[["plan", "adoption"]].assign(
        label=by_plan["adoption"].map(lambda a: f"{a:.0%}")
    )
    return {
        "tooltip": {
            "trigger": "axis",
            "axisPointer": {"type": "shadow"},
            "valueFormatter": "percent",
        },
        "grid": {"top": 0, "left": 14, "right": 44, "bottom": 0, "containLabel": True},
        "dataset": {"source": source},
        "yAxis": {"type": "category", "inverse": True, "axisTick": {"show": False}},
        "xAxis": {"type": "value", "show": False, "max": 1},
        "series": [
            {
                "type": "bar",
                "name": "Adoption",
                "barWidth": "56%",
                "showBackground": True,
                "backgroundStyle": {"opacity": 0.06},
                "encode": {"y": "plan", "x": "adoption", "tooltip": ["adoption"]},
                "label": {"show": True, "position": "right", "formatter": "{@label}"},
            }
        ],
    }


def recent_launches(launches: pd.DataFrame, theme: Theme) -> Option:
    """Adoption of recently launched features over a faint bar at their target."""
    source = launches.assign(
        label=[
            f"{a:.0%} of {t:.0%} target"
            for a, t in zip(launches["adoption"], launches["target"], strict=True)
        ],
        # The label sits past whichever bar is longer.
        end=launches[["adoption", "target"]].max(axis=1),
    )[["feature", "adoption", "target", "end", "label"]]
    return {
        "tooltip": {
            "trigger": "axis",
            "axisPointer": {"type": "shadow"},
            "valueFormatter": "percent",
        },
        "grid": {"top": 8, "left": 14, "right": 4, "bottom": 0, "containLabel": True},
        "dataset": {"source": source},
        "yAxis": {"type": "category", "inverse": True, "axisTick": {"show": False}},
        "xAxis": {"type": "value", "show": False, "max": float(launches["target"].max()) * 1.9},
        "series": [
            {
                "type": "bar",
                "name": "Launch target",
                "barWidth": "52%",
                "barGap": "-100%",
                "silent": True,
                "itemStyle": {"color": with_alpha(theme.gray, 0.2)},
                "encode": {"y": "feature", "x": "target"},
            },
            {
                "type": "bar",
                "name": "Adoption",
                "barWidth": "52%",
                "barGap": "-100%",
                "itemStyle": {"color": theme.palette[0]},
                "encode": {"y": "feature", "x": "adoption"},
            },
            {
                "type": "bar",
                "name": "Label",
                "barWidth": "52%",
                "barGap": "-100%",
                "silent": True,
                "tooltip": {"show": False},
                "itemStyle": {"color": "rgba(0, 0, 0, 0)"},
                "encode": {"y": "feature", "x": "end"},
                "label": {"show": True, "position": "right", "formatter": "{@label}"},
            },
        ],
    }


def uses_by_area(by_area: pd.DataFrame) -> Option:
    return {
        "tooltip": {
            "trigger": "axis",
            "axisPointer": {"type": "shadow"},
            "valueFormatter": "%,d uses",
        },
        "grid": {"top": 0, "left": 14, "right": 48, "bottom": 0, "containLabel": True},
        "dataset": {"source": by_area},
        "yAxis": {"type": "category", "inverse": True, "axisTick": {"show": False}},
        "xAxis": {"type": "value", "show": False},
        "series": [
            {
                "type": "bar",
                "name": "Weekly uses",
                "barWidth": "58%",
                "encode": {"y": "area", "x": "uses"},
                "label": {"show": True, "position": "right", "formatter": "compact"},
            }
        ],
    }
