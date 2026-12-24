"""Verdant annual sustainability report: a long-form, interactive report page.

Demonstrates:
- A centered editorial layout: overline, hero metrics, numbered chapters with
  narrative text, unframed figures (``st.card(border=False)``), pull figures in
  side columns, and key-value tables
- Report filters (year and sites) in the sidebar, bound to the URL, with a
  table of contents of anchor links
- Layout-first loading: the main script writes every heading and introduction
  and holds each figure's slot with ``st.skeleton``; the figures load in
  ``@st.fragment(parallel=True)``
- ECharts: a sunburst that drills into a scope on click, stacked bars with a
  baseline marker, stacked energy areas with milestone annotations, a sankey of
  energy flows, a calendar heatmap, a benchmark radar, and a Monte Carlo fan
  chart for the pathway to net zero
- A scenario explorer: presets and levers bound to the URL rerun only their
  fragment
- A methodology drawer (``@st.dialog(position="right")``) and a deferred zip
  download of the filtered data
- The Verdant dual light/dark theme in ``.streamlit/config.toml``
"""

from __future__ import annotations

from typing import TYPE_CHECKING

import streamlit as st

import charts
import data
from components import chapter, methodology_drawer, pct, table_of_contents, trend_badge

if TYPE_CHECKING:
    pass

st.set_page_config(
    page_title="Verdant sustainability report",
    page_icon=":material/eco:",
    layout="centered",
)

# Skeleton heights match the content that replaces them at desktop width.
# Narrow viewports stack the side-by-side figures, so those grow there.
HERO_HEIGHT = 166
HERO_TILE_MIN_WIDTH = 150
FIGURE_HEIGHT = charts.FIGURE_HEIGHT
EMISSIONS_HEIGHT = 474
SCOPE_HEIGHT = 427
ENERGY_HEIGHT = 457
SANKEY_HEIGHT = 517
CALENDAR_HEIGHT = 196
PULL_HEIGHT = 126
SITES_HEIGHT = 697
PATHWAY_HEIGHT = 430
PATHWAY_BODY_HEIGHT = 629  # Figure 6 plus its metric row
SCOPE_SHORT = {"Scope 1": "direct", "Scope 2": "energy", "Scope 3": "value chain"}
# (key, label, min, max, step, format, help)
LEVERS = (
    ("renewables_2030", "Renewable electricity by 2030", 30, 100, 5, "%d%%", None),
    ("fleet_ev_2035", "Fleet electrified by 2035", 0, 100, 5, "%d%%", None),
    ("heat_electrified_2040", "Process heat electrified by 2040", 0, 100, 5, "%d%%", None),
    (
        "biogas_2040",
        "Biomethane in remaining gas by 2040",
        0,
        100,
        5,
        "%d%%",
        "Share of the gas still burned in 2040 that is biomethane instead of fossil gas.",
    ),
    ("efficiency", "Efficiency gains per year", 0.0, 4.0, 0.25, "%.2f%%", None),
    (
        "removals_kt",
        "Carbon removals in 2040",
        0,
        60,
        5,
        "%d kt",
        "Permanent removals that neutralize residual emissions. They don't count toward 2030.",
    ),
)
LEVER_KEYS = tuple(lever[0] for lever in LEVERS)


def reset_filters() -> None:
    # Assign the keys: deleting them would leave the bound values in the URL.
    st.session_state.year = data.LATEST_YEAR
    st.session_state.sites = []


def apply_preset() -> None:
    preset = st.session_state.preset
    if preset is None:
        return
    for key, value in data.PRESETS[preset].as_dict.items():
        st.session_state[key] = value


def clear_preset() -> None:
    st.session_state.preset = None


# =============================================================================
# Figures (each loads inside a skeleton drawn by the main script)
# =============================================================================


@st.fragment(parallel=True)
def hero_metrics(filters: data.Filters) -> None:
    report = data.load_report()
    sites = filters.site_list
    by_year = data.emissions_by_year(report, sites).loc[: filters.year]
    total = by_year.sum(axis=1) / 1000
    ops = (by_year["Scope 1"] + by_year["Scope 2"]) / 1000
    renewables = data.renewable_share(report, sites).loc[: filters.year]
    intensity = data.energy_intensity(report, sites).loc[: filters.year]
    base = data.BASELINE_YEAR

    # Two two-column grids in a two-column grid: four across, then two by two,
    # then one per row, and never three plus one.
    # The outer minimum is two tiles plus the medium gap (2rem, 32px here).
    with st.grid(2, gap="medium", min_column_width=2 * HERO_TILE_MIN_WIDTH + 32):
        with st.grid(2, gap="medium", min_column_width=HERO_TILE_MIN_WIDTH):
            st.metric(
                "Total emissions",
                charts.kt(total.iloc[-1]),
                pct(total.iloc[-1] / total[base] - 1),
                delta_color="inverse",
                delta_description=f"vs. {base}",
                chart_data=total,
                chart_type="area",
                help="Scopes 1, 2 (market-based), and 3, in tonnes of CO₂ equivalent.",
            )
            st.metric(
                "Scope 1+2",
                charts.kt(ops.iloc[-1]),
                pct(ops.iloc[-1] / ops[base] - 1),
                delta_color="inverse",
                delta_description=f"vs. {base}",
                chart_data=ops,
                chart_type="area",
                help="Operational emissions: what our sites burn and the power they buy.",
            )
        with st.grid(2, gap="medium", min_column_width=HERO_TILE_MIN_WIDTH):
            st.metric(
                "Renewable power",
                pct(renewables.iloc[-1], signed=False),
                f"{(renewables.iloc[-1] - renewables.iloc[-2]) * 100:+.1f} pts",
                delta_description=f"vs. {filters.year - 1}",
                chart_data=renewables * 100,
                chart_type="bar",
                help="PPAs and on-site solar as a share of all electricity used.",
            )
            st.metric(
                "Energy intensity",
                f"{intensity.iloc[-1]:,.0f}",
                pct(intensity.iloc[-1] / intensity[base] - 1),
                delta_color="inverse",
                delta_description=f"vs. {base}",
                chart_data=intensity,
                chart_type="line",
                help="MWh of energy used per million dollars of revenue.",
            )

@st.fragment(parallel=True)
def emissions_figure(filters: data.Filters) -> None:
    """Sunburst of scopes and categories; a click drills into one slice."""
    report = data.load_report()
    sites = filters.site_list
    tree = data.emissions_tree(report, sites, filters.year)
    chart_col, detail_col = st.columns([5, 4], gap="large", vertical_alignment="center")
    with chart_col.card(
        f"Figure 1 · Emissions by source, FY{filters.year}",
        caption="Inner ring: scopes 1, 2, and 3. Outer ring: categories. Click a slice for its trend.",
        border=False,
    ):
        event = st.echarts_chart(
            charts.emissions_sunburst(tree),
            on_select="rerun",
            key="emissions_sunburst",
            height=FIGURE_HEIGHT,
            alt=f"Emissions by scope and category in FY{filters.year}, dominated by purchased goods",
        )
    selected = [index for group in event.selection.selected for index in group["data_indices"]]
    with detail_col:
        scope, category = _slice(selected[0] if selected else None)
        _slice_detail(report, sites, filters, scope, category)


def _slice(index: int | None) -> tuple[str | None, str | None]:
    """Map a sunburst data index to its scope and category.

    The indices number the nodes depth-first (each scope before its
    categories), starting at 0 with the first scope.
    """
    if index is None:
        return None, None
    flat: list[tuple[str | None, str | None]] = []
    for scope in data.SCOPES:
        flat.append((scope, None))
        flat.extend((scope, c) for c in data.CATEGORIES[scope])
    if 0 <= index < len(flat):
        return flat[index]
    return None, None


def _slice_detail(
    report: data.Report,
    sites: list[str],
    filters: data.Filters,
    scope: str | None,
    category: str | None,
) -> None:
    tree = data.emissions_tree(report, sites, filters.year)
    total = tree["kt"].sum()
    if scope is None:
        shares = tree.groupby("scope", sort=False)["kt"].sum()
        st.markdown("**Share of the footprint**")
        st.table(
            {
                f"{s} · {SCOPE_SHORT[s]}": f"{charts.kt(v)} ({v / total:.0%})"
                for s, v in shares.items()
            },
            border="horizontal",
            alt="Emissions per scope and its share of the total",
        )
        st.caption(
            f"Scope 3 makes up {shares['Scope 3'] / total:.0%} of the footprint, so supplier "
            "programs matter more than any single site."
        )
        return
    history = data.category_history(report, sites, scope, category)
    history = history[history["year"].astype(int) <= filters.year]
    now, then = history["kt"].iloc[-1], history["kt"].iloc[0]
    st.metric(
        category or f"{scope} total",
        charts.kt(now),
        pct(now / then - 1) if then else None,
        delta_color="inverse",
        delta_description=f"vs. {data.BASELINE_YEAR}",
        help=data.SCOPE_LABELS[scope],
    )
    st.echarts_chart(
        charts.category_bars(history, scope),
        height=170,
        alt=f"{category or scope} emissions per year since {data.BASELINE_YEAR}",
    )
    st.caption(
        f"{now / total:.1%} of all emissions in FY{filters.year}. Double-click the chart to clear."
    )


@st.fragment(parallel=True)
def scope_figure(filters: data.Filters, scope: str) -> None:
    report = data.load_report()
    wide = data.scope_breakdown(report, filters.site_list, scope)
    st.echarts_chart(
        charts.scope_trend(wide, filters.year),
        height=360,
        alt=f"{scope} emissions per year by category since {data.BASELINE_YEAR}",
    )
    totals = wide.set_index("year").sum(axis=1)
    change = totals[str(filters.year)] / totals[str(data.BASELINE_YEAR)] - 1
    largest = wide.set_index("year").loc[str(filters.year)].idxmax()
    st.markdown(
        f"{scope} emissions were **{charts.kt(totals[str(filters.year)])}** in FY{filters.year} "
        f"{trend_badge(change)}. The largest category is **{largest.lower()}**."
    )


@st.fragment(parallel=True)
def energy_figure(filters: data.Filters) -> None:
    report = data.load_report()
    sites = filters.site_list
    wide = data.energy_mix(report, sites)
    with st.card(
        "Figure 2 · Energy use by source",
        caption="GWh per year. Vertical lines mark program milestones.",
        border=False,
    ):
        st.echarts_chart(
            charts.energy_mix(wide),
            height=FIGURE_HEIGHT,
            alt="Energy use by source since 2019, with renewables growing and grid power shrinking",
        )


@st.fragment(parallel=True)
def ppa_pull_figure(filters: data.Filters) -> None:
    report = data.load_report()
    mix = data.energy_mix(report, filters.site_list).set_index("year")
    ppa = mix["Wind and solar PPAs"]
    st.metric(
        "New wind and solar",
        f"{ppa[str(filters.year)]:,.0f} GWh",
        f"{ppa[str(filters.year)] / mix.loc[str(filters.year)].sum():.0%} of all energy",
        delta_arrow="off",
        border=True,
        help="Electricity from power purchase agreements with new wind and solar farms.",
    )


@st.fragment(parallel=True)
def sankey_figure(filters: data.Filters) -> None:
    report = data.load_report()
    energy, uses = data.energy_flows(report, filters.site_list, filters.year)
    with st.card(
        f"Figure 3 · Where energy goes, FY{filters.year}",
        caption="From each source, through our sites, to what it powers (GWh). Hover a band to trace it.",
        border=False,
    ):
        st.echarts_chart(
            charts.energy_sankey(energy, uses),
            height=460,
            alt=f"Energy flows from sources through sites to end uses in FY{filters.year}",
        )


@st.fragment(parallel=True)
def calendar_figure(filters: data.Filters) -> None:
    """Draws its own card: the region picker reruns only this figure."""
    with st.card(
        f"Figure 4 · Daily grid carbon intensity, {filters.year}",
        caption="Grams of CO₂e per kWh on the local grid. Stronger color means dirtier power.",
        border=False,
    ) as card:
        site = card.header_extras.selectbox(
            "Site",
            filters.site_list,
            key="calendar_site",
            label_visibility="collapsed",
            width=150,
        )
        with st.skeleton(height=CALENDAR_HEIGHT):
            report = data.load_report()
            daily = data.grid_daily(report, site, filters.year)
            st.echarts_chart(
                charts.grid_calendar(daily, filters.year),
                height=CALENDAR_HEIGHT,
                alt=f"Daily grid carbon intensity at {site} in {filters.year}",
            )
    monthly = daily.groupby(daily["date"].dt.month_name())["intensity"].mean()
    best, worst = monthly.idxmin(), monthly.idxmax()
    st.markdown(
        f"At **{site}**, the grid was cleanest in :green[**{best}**] "
        f"({monthly[best]:,.0f} g/kWh) and dirtiest in :orange[**{worst}**] "
        f"({monthly[worst]:,.0f} g/kWh). Shifting flexible loads such as compressed air "
        f"and furnace preheating toward clean days cuts scope 2 without new equipment."
    )


@st.fragment(parallel=True)
def sites_figure(filters: data.Filters) -> None:
    """Site table; the selected row drives the benchmark radar."""
    report = data.load_report()
    table = data.site_table(report, filters.site_list, filters.year)
    event = st.dataframe(
        table,
        column_config={
            "Scope 1+2": st.column_config.NumberColumn(format="%.1f kt"),
            "Since 2019": st.column_config.NumberColumn(format="%+.0f%%"),
            "Renewable power": st.column_config.ProgressColumn(
                format="%.0f%%", min_value=0, max_value=100
            ),
            "Trend 2019–": st.column_config.LineChartColumn("Trend since 2019 (kt)", y_min=0),
            "Activity": None,
        },
        hide_index=True,
        on_select="rerun",
        selection_mode="single-row",
        selection_default={"selection": {"rows": [0]}},
        key="site_table",
        alt=f"Operational emissions and renewable power per site in FY{filters.year}",
    )
    # The selection keeps its row position when the site filter shrinks the table.
    rows = [r for r in event.selection.rows if r < len(table)]
    site = table.iloc[rows[0] if rows else 0]["Site"]
    meta = next(s for s in data.SITES if s.name == site)
    scores = data.site_scores(report, filters.year)
    radar_col, profile_col = st.columns([3, 2], gap="large", vertical_alignment="center")
    with radar_col.card(
        f"Figure 5 · {site} against the fleet",
        caption="Scores from 0 to 100; higher is better. Select a row to compare another site.",
        border=False,
    ):
        st.echarts_chart(
            charts.site_radar(scores, site),
            height=360,
            alt=f"Sustainability scores for {site} compared with the fleet average",
        )
    with profile_col:
        row = table.set_index("Site").loc[site]
        st.table(
            {
                ":material/location_on: Country": meta.country,
                ":material/factory: Activity": meta.activity,
                ":material/bolt: Grid": f"{meta.grid_region}",
                ":material/co2: Scope 1+2": f"{row['Scope 1+2']:,.1f} kt",
                ":material/trending_down: Since 2019": f"{row['Since 2019']:+.0f}%",
                ":material/solar_power: Renewables": f"{row['Renewable power']:.0f}%",
            },
            border="horizontal",
            alt=f"Profile of the {site} site",
        )
        strongest = scores.loc[site].idxmax()
        weakest = scores.loc[site].idxmin()
        st.caption(f"Strongest: {strongest.lower()}. Most room to improve: {weakest.lower()}.")


@st.fragment(parallel=True)
def pathway_explorer() -> None:
    """Levers rerun only this fragment; the simulation is cached per setting."""
    defaults = data.PRESETS["Committed plan"].as_dict
    with st.card(
        "Scenario levers",
        icon=":material/tune:",
        caption="Start from a scenario, then move any lever. The URL keeps your settings.",
        height="content",
    ) as card:
        card.header_extras.pills(
            "Scenario",
            list(data.PRESETS),
            key="preset",
            on_change=apply_preset,
            label_visibility="collapsed",
        )
        for column, levers in zip(
            st.columns(2, gap="large"), (LEVERS[:3], LEVERS[3:]), strict=True
        ):
            with column:
                for key, label, low, high, step, fmt, help_text in levers:
                    st.slider(
                        label,
                        low,
                        high,
                        defaults[key],
                        step=step,
                        format=fmt,
                        key=key,
                        help=help_text,
                        bind="query-params",
                        on_change=clear_preset,
                    )
    levers = data.Levers(**{k: st.session_state[k] for k in LEVER_KEYS})

    with st.skeleton(height=PATHWAY_BODY_HEIGHT):
        report = data.load_report()
        projection = data.simulate_pathway(data.pathway_baseline(report), levers)
        with st.card(
            "Figure 6 · Scope 1+2 pathway to 2040",
            caption="Reported emissions, the projected range (middle 50% and 80% of simulations), "
            "and the target.",
            border=False,
        ):
            st.echarts_chart(
                charts.pathway(projection),
                height=PATHWAY_HEIGHT,
                key="pathway_chart",
                alt="Projected scope 1 and 2 emissions to 2040 against the net-zero target",
            )
        at = projection.set_index("year")
        interim = at.loc[str(data.INTERIM_TARGET_YEAR)]
        final = at.loc[str(data.NET_ZERO_YEAR)]
        gap = float(interim["Median"] - interim["Target"])
        on_track = float(projection["on_track_2030"].iloc[0])
        chance = "Likely" if on_track >= 0.66 else "Uncertain" if on_track >= 0.33 else "Unlikely"
        gap_col, chance_col, residual_col = st.columns(3)
        gap_col.metric(
            f"Versus the {data.INTERIM_TARGET_YEAR} target",
            charts.kt(abs(gap)),
            "Ahead" if gap <= 0 else "Behind",
            delta_color="normal" if gap <= 0 else "inverse",
            delta_arrow="off",
            border=True,
            height="stretch",
            help="Median projection for 2030 compared with the −42% target.",
        )
        chance_col.metric(
            f"Chance of meeting {data.INTERIM_TARGET_YEAR}",
            f"{on_track:.0%}",
            chance,
            delta_color="normal"
            if chance == "Likely"
            else "off"
            if chance == "Uncertain"
            else "inverse",
            delta_arrow="off",
            border=True,
            height="stretch",
            help="Share of simulations at or under the interim target.",
        )
        residual_col.metric(
            f"Left in {data.NET_ZERO_YEAR}",
            charts.kt(max(float(final["Median"]), 0)),
            "Net zero" if final["Median"] <= 1 else "To close",
            delta_color="normal" if final["Median"] <= 1 else "inverse",
            delta_arrow="off",
            border=True,
            height="stretch",
            help="Median net emissions after carbon removals.",
        )


# =============================================================================
# Page
# =============================================================================

with st.sidebar:
    st.markdown("**Verdant Industries**")
    st.caption("Annual sustainability report")
    year = st.selectbox(
        "Report year",
        data.REPORT_YEARS,
        index=data.REPORT_YEARS.index(data.LATEST_YEAR),
        format_func=lambda y: f"FY{y}",
        key="year",
        bind="query-params",
    )
    sites = st.pills(
        "Sites",
        data.SITE_NAMES,
        selection_mode="multi",
        key="sites",
        bind="query-params",
        help="Leave empty to include all six sites.",
    )
    st.button(
        "Reset filters",
        key="reset",
        icon=":material/restart_alt:",
        type="tertiary",
        on_click=reset_filters,
    )
    st.space("small")
    st.markdown("**Contents**")
    table_of_contents()

filters = data.Filters(year=year, sites=tuple(sites))

st.caption("Verdant Industries · Annual sustainability report")
st.title(f"Toward net zero, FY{year}", anchor=False)
st.markdown(
    "Verdant makes drivetrain components at six sites on four continents. This report "
    "covers what we emitted, the energy we used, and how far we are from our targets: "
    f"**−42% operational emissions by {data.INTERIM_TARGET_YEAR}** and "
    f"**net zero by {data.NET_ZERO_YEAR}**."
)
with st.container(horizontal=True, vertical_alignment="center", gap="small"):
    st.caption(filters.describe())
    st.space("stretch")
    st.button(
        "Methodology",
        icon=":material/menu_book:",
        type="tertiary",
        on_click=methodology_drawer,
        key="methodology",
    )
    st.download_button(
        "Data",
        lambda: data.report_zip(data.load_report(), filters),
        file_name=f"verdant-report-fy{year}.zip",
        mime="application/zip",
        icon=":material/download:",
        type="tertiary",
        on_click="ignore",
        help="Emissions, energy, and site indicators as CSV files.",
        key="download",
    )

with st.skeleton(height=HERO_HEIGHT):
    hero_metrics(filters)

chapter(
    "emissions",
    1,
    "Our footprint is measured in three scopes. **Scope 1** is what we burn on site and in "
    "our trucks, **scope 2** the electricity and heat we buy, and **scope 3** everything "
    "upstream and downstream: the steel we buy, the freight we book, and the products our "
    "customers run for years.",
)
with st.skeleton(height=EMISSIONS_HEIGHT):
    emissions_figure(filters)

st.subheader("How each scope changed", anchor=False)
scope_tabs = st.tabs(data.SCOPES, key="scope", bind="query-params")
for scope, tab in zip(data.SCOPES, scope_tabs, strict=True):
    if tab.open:
        with tab, st.skeleton(height=SCOPE_HEIGHT):
            scope_figure(filters, scope)

chapter(
    "energy",
    2,
    "Electricity runs our machines; natural gas still heats our furnaces and paint lines. "
    "Since 2021 we have signed power purchase agreements (PPAs) for new wind and solar "
    "farms and started to replace gas burners with heat pumps.",
)
with st.skeleton(height=ENERGY_HEIGHT):
    energy_figure(filters)

story_col, figure_col = st.columns([3, 2], gap="large", vertical_alignment="center")
with story_col:
    st.markdown(
        "> Every PPA we sign adds new renewable capacity to the grid instead of buying "
        "certificates from existing plants."
    )
    st.caption("Head of energy procurement")
with figure_col, st.skeleton(height=PULL_HEIGHT):
    ppa_pull_figure(filters)

with st.skeleton(height=SANKEY_HEIGHT):
    sankey_figure(filters)

chapter(
    "grid",
    3,
    "The carbon intensity of grid power swings with the weather: wind and sun push it down, "
    "still and dark days push it up. Knowing when the grid is clean lets our sites schedule "
    "energy-hungry work for those hours.",
)
calendar_figure(filters)

chapter(
    "sites",
    4,
    "Each site starts from a different grid and a different process. A foundry on a coal-heavy "
    "grid can't be compared with a machining shop on a nuclear one, so we benchmark every site "
    "on the levers it controls.",
)
with st.skeleton(height=SITES_HEIGHT):
    sites_figure(filters)

chapter(
    "pathway",
    5,
    "We are ahead of the straight line to our 2030 target, but the last tonnes are the "
    "hardest: high-temperature heat, the fleet, and a grid that we don't control. Move the "
    "levers to see which programs close the gap to 2040. The pathway covers all six sites.",
)
pathway_explorer()

chapter(
    "about",
    6,
    "Figures follow the GHG Protocol and use the market-based method for scope 2. Open the "
    "methodology for boundaries, emission factors, and how the pathway model works.",
)
with st.expander("Restatements and limitations", icon=":material/info:"):
    st.markdown(
        "- Scope 3 category 1 now uses supplier-specific factors for steel and aluminum "
        "(72% of spend), which lowered the 2019 baseline by 3%.\n"
        "- Refrigerant leaks are estimated from service records where meters are missing.\n"
        "- Grid intensities are hourly market averages, aggregated to days."
    )
st.space("medium")
st.caption(
    "All data in this report is synthetic and generated for demonstration. Built with Streamlit.",
    text_alignment="center",
)
