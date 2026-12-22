"""Seeded mock data and cached loaders for the Verdant sustainability report.

Every number is synthetic. Replace ``_build_report`` with queries against your
energy and emissions ledger (for example through ``st.connection``).
"""

from __future__ import annotations

import io
import time
import zipfile
from dataclasses import dataclass

import numpy as np
import pandas as pd
import streamlit as st

# Stand-in for warehouse latency, so the layout-first loading shows. Set it to 0
# once the loaders read real data.
SIMULATED_LATENCY_S = 0.9

YEARS = list(range(2019, 2026))
BASELINE_YEAR = 2019
LATEST_YEAR = 2025
REPORT_YEARS = [2021, 2022, 2023, 2024, 2025]
INTERIM_TARGET_YEAR = 2030
INTERIM_TARGET_CUT = 0.42  # Scope 1 and 2 cut vs. 2019, in line with 1.5 °C
NET_ZERO_YEAR = 2040

# Series order follows the theme's categorical palette slots, so each source
# keeps its color in every chart: renewables first (bottom of the stacks).
SOURCES = [
    "Wind and solar PPAs",
    "On-site solar",
    "Grid electricity",
    "Natural gas",
    "Biogas",
    "Fleet fuel",
]
ELECTRIC_SOURCES = SOURCES[:3]
RENEWABLE_SOURCES = SOURCES[:2]
USES = ["Machinery and motors", "Process heat", "HVAC", "Lighting and IT", "Fleet"]

SCOPES = ["Scope 1", "Scope 2", "Scope 3"]
SCOPE_LABELS = {
    "Scope 1": "Direct: fuels, fleet, refrigerants, process",
    "Scope 2": "Purchased electricity and heat",
    "Scope 3": "Value chain: suppliers, logistics, products",
}
CATEGORIES = {
    "Scope 1": [
        "Natural gas combustion",
        "Fleet fuel",
        "Refrigerant leaks",
        "Process emissions",
    ],
    "Scope 2": ["Purchased electricity", "Purchased heat and steam"],
    "Scope 3": [
        "Purchased goods and services",
        "Upstream transport",
        "Use of sold products",
        "End-of-life treatment",
        "Travel and commuting",
        "Waste and other",
    ],
}

# Emission factors (t CO2e per MWh).
GAS_FACTOR = 0.202
FLEET_FACTOR = 0.267
HEAT_PUMP_COP = 3.0
EV_EFFICIENCY = 3.0


@dataclass(frozen=True)
class Site:
    name: str
    country: str
    activity: str
    grid_region: str
    grid_2019: float  # Grid carbon intensity in 2019, g CO2e per kWh
    grid_decline: float  # Yearly decline of the grid intensity
    elec_gwh: float  # 2019 consumption
    gas_gwh: float
    fleet_gwh: float
    revenue_musd: float
    ppa_start: int | None  # First year with a PPA
    ppa_share: float  # Share of electricity the PPA covers once ramped
    solar_mw: float  # On-site solar capacity by 2025
    winter_peak: float  # Seasonal swing of the grid intensity (+ = winter peak)
    process_t: float  # Process emissions in 2019


SITES = (
    Site("Rotterdam", "Netherlands", "Assembly and paint", "NL", 390, 0.07, 92, 120, 14, 410, 2021, 0.5, 6.0, 0.18, 3200),
    Site("Lyon", "France", "Precision machining", "FR", 62, 0.03, 64, 38, 6, 290, None, 0.0, 2.5, 0.25, 400),
    Site("Gdańsk", "Poland", "Foundry", "PL", 760, 0.04, 118, 210, 9, 260, 2023, 0.28, 3.0, 0.12, 18500),
    Site("Columbus", "United States", "Final assembly", "US · PJM", 440, 0.05, 136, 96, 22, 520, 2022, 0.38, 8.0, 0.08, 900),
    Site("Monterrey", "Mexico", "Stamping", "MX", 430, 0.02, 84, 54, 12, 240, 2024, 0.32, 5.0, -0.1, 600),
    Site("Pune", "India", "Electronics", "IN", 710, 0.025, 58, 18, 7, 210, 2023, 0.36, 4.0, -0.14, 300),
)  # fmt: skip
SITE_NAMES = [s.name for s in SITES]

MILESTONES = {
    "2021": "First wind PPA",
    "2023": "Gdańsk heat pumps",
    "2024": "EV fleet rollout",
}


@dataclass(frozen=True)
class Report:
    """All report tables. Long format; filter and pivot outside the cache."""

    energy: pd.DataFrame  # year, site, source, gwh
    uses: pd.DataFrame  # year, site, use, gwh
    emissions: pd.DataFrame  # year, site, scope, category, t
    site_years: pd.DataFrame  # year, site, revenue, re_share, waste, water, heat_elec
    grid_daily: pd.DataFrame  # date, site, intensity


@dataclass(frozen=True)
class Filters:
    year: int
    sites: tuple[str, ...]

    @property
    def site_list(self) -> list[str]:
        return list(self.sites) if self.sites else SITE_NAMES

    def describe(self) -> str:
        scope = ", ".join(self.sites) if self.sites else "all six sites"
        return f"FY{self.year} · {scope} · compared with the {BASELINE_YEAR} baseline"


def _ramp(year: int, start: int, end: int, lo: float, hi: float) -> float:
    if year <= start:
        return lo
    if year >= end:
        return hi
    return lo + (hi - lo) * (year - start) / (end - start)


def _build_report() -> Report:
    rng = np.random.default_rng(2025)
    energy, uses, emissions, site_years, daily = [], [], [], [], []
    revenue_total = dict.fromkeys(YEARS, 0.0)

    for site in SITES:
        for year in YEARS:
            t = year - BASELINE_YEAR
            covid = 0.86 if year == 2020 else 0.95 if year == 2021 else 1.0
            volume = 1.025**t * covid * rng.normal(1, 0.015)
            efficiency = 0.985**t
            heat_elec = _ramp(year, 2020, 2025, 0.0, 0.16 if site.name == "Gdańsk" else 0.1)
            ev_share = _ramp(year, 2022, 2025, 0.0, 0.2)
            biogas_share = _ramp(
                year,
                2020,
                2025,
                0.0,
                0.18 if site.name in {"Rotterdam", "Lyon"} else 0.04,
            )

            heat_demand = site.gas_gwh * volume * efficiency
            heat_e = heat_demand * heat_elec / HEAT_PUMP_COP
            gas_total = heat_demand * (1 - heat_elec)
            biogas = gas_total * biogas_share
            gas = gas_total - biogas
            fleet_demand = site.fleet_gwh * volume
            fleet = fleet_demand * (1 - ev_share)
            ev_e = fleet_demand * ev_share / EV_EFFICIENCY
            base_e = site.elec_gwh * volume * efficiency
            elec = base_e + heat_e + ev_e

            solar = min(elec * 0.12, site.solar_mw * 1.15 * _ramp(year, 2019, 2025, 0.15, 1.0))
            ppa = (
                elec * site.ppa_share * _ramp(year, site.ppa_start - 1, site.ppa_start + 1, 0, 1)
                if site.ppa_start
                else 0.0
            )
            if site.name == "Lyon":
                # Low-carbon grid; buys certificates instead of a PPA.
                ppa = elec * _ramp(year, 2019, 2025, 0.1, 0.5)
            grid = elec - solar - ppa
            grid_factor = site.grid_2019 * (1 - site.grid_decline) ** t

            for source, gwh in zip(SOURCES, [ppa, solar, grid, gas, biogas, fleet], strict=True):
                energy.append((year, site.name, source, gwh))
            for use, gwh in zip(
                USES,
                [
                    base_e * 0.62,
                    heat_e + gas_total * 0.78,
                    base_e * 0.26 + gas_total * 0.22,
                    base_e * 0.12,
                    fleet + ev_e,
                ],
                strict=True,
            ):
                uses.append((year, site.name, use, gwh))

            scope1 = [
                gas * 1000 * GAS_FACTOR,
                fleet * 1000 * FLEET_FACTOR,
                (2600 if site.name == "Columbus" else 1400) * 0.93**t * rng.normal(1, 0.08),
                site.process_t * volume * (0.97**t),
            ]
            scope2 = [
                grid * grid_factor,  # GWh * g/kWh = t
                (4200 if site.name in {"Gdańsk", "Columbus"} else 600) * 0.96**t,
            ]
            for category, value in zip(CATEGORIES["Scope 1"], scope1, strict=True):
                emissions.append((year, site.name, "Scope 1", category, value))
            for category, value in zip(CATEGORIES["Scope 2"], scope2, strict=True):
                emissions.append((year, site.name, "Scope 2", category, value))

            revenue = site.revenue_musd * 1.04**t * covid
            revenue_total[year] += revenue
            site_years.append(
                (
                    year,
                    site.name,
                    revenue,
                    (solar + ppa) / elec,
                    min(0.97, 0.62 + 0.045 * t + rng.normal(0, 0.02)),
                    min(
                        0.9,
                        0.3
                        + 0.06 * t * (1.4 if site.name in {"Pune", "Monterrey"} else 1)
                        + rng.normal(0, 0.02),
                    ),
                    heat_elec,
                )
            )

        for year in REPORT_YEARS:
            days = pd.date_range(f"{year}-01-01", f"{year}-12-31", freq="D")
            doy = days.dayofyear.to_numpy()
            base = site.grid_2019 * (1 - site.grid_decline) ** (year - BASELINE_YEAR)
            seasonal = 1 + site.winter_peak * np.cos(2 * np.pi * (doy - 15) / 365.25)
            weekend = np.where(days.dayofweek.to_numpy() >= 5, 0.93, 1.0)
            noise = np.zeros(len(days))
            for i in range(1, len(days)):
                noise[i] = 0.72 * noise[i - 1] + rng.normal(0, 0.07)
            values = np.clip(base * seasonal * weekend * (1 + noise), 15, None)
            daily.append(pd.DataFrame({"date": days, "site": site.name, "intensity": values}))

    # Scope 3 is booked company-wide, then allocated to sites by revenue.
    scope3_2019 = {
        "Purchased goods and services": 820_000,
        "Upstream transport": 140_000,
        "Use of sold products": 360_000,
        "End-of-life treatment": 60_000,
        "Travel and commuting": 45_000,
        "Waste and other": 25_000,
    }
    scope3_trend = {
        "Purchased goods and services": 0.985,
        "Upstream transport": 0.975,
        "Use of sold products": 0.96,
        "End-of-life treatment": 0.99,
        "Travel and commuting": 0.97,
        "Waste and other": 0.94,
    }
    site_years_df = pd.DataFrame(
        site_years,
        columns=[
            "year",
            "site",
            "revenue",
            "re_share",
            "waste_diverted",
            "water_recycled",
            "heat_electrified",
        ],
    )
    for row_year, row_site, row_revenue, *_ in site_years:
        t = row_year - BASELINE_YEAR
        share = row_revenue / revenue_total[row_year]
        for category, base in scope3_2019.items():
            covid = (
                0.55 if (category == "Travel and commuting" and row_year in {2020, 2021}) else 1.0
            )
            value = base * 1.03**t * scope3_trend[category] ** t * covid * share
            emissions.append((row_year, row_site, "Scope 3", category, value * rng.normal(1, 0.02)))

    return Report(
        energy=pd.DataFrame(energy, columns=["year", "site", "source", "gwh"]),
        uses=pd.DataFrame(uses, columns=["year", "site", "use", "gwh"]),
        emissions=pd.DataFrame(emissions, columns=["year", "site", "scope", "category", "t"]),
        site_years=site_years_df,
        grid_daily=pd.concat(daily, ignore_index=True),
    )


@st.cache_data(ttl="1h", show_spinner="Reading the emissions ledger…")
def load_report() -> Report:
    """Load every report table. Replace the generator with your ledger queries."""
    time.sleep(SIMULATED_LATENCY_S)
    return _build_report()


# =============================================================================
# Cheap views on the cached report (run outside the cache)
# =============================================================================


def emissions_by_year(report: Report, sites: list[str]) -> pd.DataFrame:
    """Yearly totals per scope (columns Scope 1, Scope 2, Scope 3), index year."""
    df = report.emissions[report.emissions["site"].isin(sites)]
    return df.pivot_table(index="year", columns="scope", values="t", aggfunc="sum")


def scope_breakdown(report: Report, sites: list[str], scope: str) -> pd.DataFrame:
    """Wide frame: year (as string) plus one column per category of ``scope``, in kt."""
    df = report.emissions[
        (report.emissions["site"].isin(sites)) & (report.emissions["scope"] == scope)
    ]
    wide = df.pivot_table(index="year", columns="category", values="t", aggfunc="sum") / 1000
    wide = wide[CATEGORIES[scope]].reset_index()
    wide["year"] = wide["year"].astype(str)
    return wide


def emissions_tree(report: Report, sites: list[str], year: int) -> pd.DataFrame:
    """Scope and category totals (kt) for one year, in ``CATEGORIES`` order."""
    df = report.emissions[
        (report.emissions["site"].isin(sites)) & (report.emissions["year"] == year)
    ]
    totals = df.groupby(["scope", "category"])["t"].sum() / 1000
    rows = [
        (scope, cat, totals.get((scope, cat), 0.0)) for scope in SCOPES for cat in CATEGORIES[scope]
    ]
    return pd.DataFrame(rows, columns=["scope", "category", "kt"])


def category_history(
    report: Report, sites: list[str], scope: str, category: str | None
) -> pd.DataFrame:
    """Yearly kt for one category, or for the whole scope when ``category`` is None."""
    df = report.emissions[
        (report.emissions["site"].isin(sites)) & (report.emissions["scope"] == scope)
    ]
    if category is not None:
        df = df[df["category"] == category]
    out = (df.groupby("year")["t"].sum() / 1000).rename("kt").reset_index()
    out["year"] = out["year"].astype(str)
    return out


def energy_mix(report: Report, sites: list[str]) -> pd.DataFrame:
    """Wide frame: year (string) plus GWh per source, in ``SOURCES`` order."""
    df = report.energy[report.energy["site"].isin(sites)]
    wide = df.pivot_table(index="year", columns="source", values="gwh", aggfunc="sum")[SOURCES]
    wide = wide.reset_index()
    wide["year"] = wide["year"].astype(str)
    return wide


def renewable_share(report: Report, sites: list[str]) -> pd.Series:
    """Renewable share of electricity per year (0-1)."""
    df = report.energy[
        report.energy["site"].isin(sites) & report.energy["source"].isin(ELECTRIC_SOURCES)
    ]
    by = df.pivot_table(index="year", columns="source", values="gwh", aggfunc="sum")
    return by[RENEWABLE_SOURCES].sum(axis=1) / by.sum(axis=1)


def energy_flows(report: Report, sites: list[str], year: int) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Source → site and site → use flows (GWh) for one year."""
    energy = report.energy[(report.energy["site"].isin(sites)) & (report.energy["year"] == year)]
    uses = report.uses[(report.uses["site"].isin(sites)) & (report.uses["year"] == year)]
    return energy, uses


def energy_intensity(report: Report, sites: list[str]) -> pd.Series:
    """MWh of energy per $M of revenue, per year."""
    energy = report.energy[report.energy["site"].isin(sites)].groupby("year")["gwh"].sum()
    revenue = (
        report.site_years[report.site_years["site"].isin(sites)].groupby("year")["revenue"].sum()
    )
    return energy * 1000 / revenue


def grid_daily(report: Report, site: str, year: int) -> pd.DataFrame:
    df = report.grid_daily
    out = df[(df["site"] == site) & (df["date"].dt.year == year)][["date", "intensity"]]
    return out.reset_index(drop=True)


def site_table(report: Report, sites: list[str], year: int) -> pd.DataFrame:
    """One row per site: operational emissions, change, renewables, and a trend."""
    ops = report.emissions[report.emissions["scope"].isin(["Scope 1", "Scope 2"])]
    by_site_year = ops.pivot_table(index="site", columns="year", values="t", aggfunc="sum")
    meta = {s.name: s for s in SITES}
    re_share = report.site_years.set_index(["site", "year"])["re_share"].to_dict()
    rows = []
    for name in sites:
        history = by_site_year.loc[name]
        rows.append(
            {
                "Site": name,
                "Activity": meta[name].activity,
                "Scope 1+2": history[year] / 1000,
                "Since 2019": (history[year] / history[BASELINE_YEAR] - 1) * 100,
                "Renewable power": re_share[(name, year)] * 100,
                "Trend 2019–": (history.loc[:year].to_numpy(dtype=float) / 1000).round(1).tolist(),
            }
        )
    return pd.DataFrame(rows)


def site_scores(report: Report, year: int) -> pd.DataFrame:
    """Benchmark scores (0-100, higher is better) per site for the radar."""
    sy = report.site_years[report.site_years["year"] == year].set_index("site")
    energy = report.energy[report.energy["year"] == year].groupby("site")["gwh"].sum()
    ops = (
        report.emissions[
            (report.emissions["year"] == year)
            & report.emissions["scope"].isin(["Scope 1", "Scope 2"])
        ]
        .groupby("site")["t"]
        .sum()
    )
    intensity = energy * 1000 / sy["revenue"]
    carbon = ops / sy["revenue"]
    scores = pd.DataFrame(
        {
            "Renewable power": sy["re_share"] * 100,
            "Energy efficiency": intensity.min() / intensity * 100,
            "Carbon efficiency": carbon.min() / carbon * 100,
            "Waste diverted": sy["waste_diverted"] * 100,
            "Water recycled": sy["water_recycled"] * 100,
            "Heat electrified": sy["heat_electrified"] * 100 / 0.2,
        }
    ).clip(upper=100)
    return scores.loc[SITE_NAMES].round(0)


def report_zip(report: Report, filters: Filters) -> bytes:
    """The filtered report tables as CSV files in one zip."""
    sites = filters.site_list
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as zf:
        for name, df in (
            ("emissions.csv", report.emissions),
            ("energy.csv", report.energy),
            ("energy_uses.csv", report.uses),
            ("site_indicators.csv", report.site_years),
        ):
            zf.writestr(name, df[df["site"].isin(sites)].to_csv(index=False))
    return buffer.getvalue()


# =============================================================================
# Pathway scenario
# =============================================================================


@dataclass(frozen=True)
class Levers:
    renewables_2030: int = 80  # % of electricity
    fleet_ev_2035: int = 60  # % of fleet energy
    heat_electrified_2040: int = 45  # % of process heat
    biogas_2040: int = 25  # % of remaining gas replaced by biomethane
    efficiency: float = 1.5  # % less energy per unit per year
    removals_kt: int = 15  # Carbon removals per year by 2040

    @property
    def as_dict(self) -> dict[str, float]:
        return {
            "renewables_2030": self.renewables_2030,
            "fleet_ev_2035": self.fleet_ev_2035,
            "heat_electrified_2040": self.heat_electrified_2040,
            "biogas_2040": self.biogas_2040,
            "efficiency": self.efficiency,
            "removals_kt": self.removals_kt,
        }


PRESETS = {
    "Current policy": Levers(50, 25, 15, 10, 0.5, 0),
    "Committed plan": Levers(80, 60, 45, 25, 1.5, 15),
    "Accelerated": Levers(100, 100, 90, 50, 2.5, 45),
}


@dataclass(frozen=True)
class Baseline:
    """Company-wide 2025 operational baseline for the pathway model."""

    elec_mwh: float
    re_share: float
    grid_t_per_mwh: float  # Market-based factor of the remaining grid power
    gas_mwh: float
    biogas_share: float  # Biomethane share of all gas burned
    fleet_mwh: float
    other_t: float  # Refrigerants, process, purchased heat
    history: tuple[tuple[int, float], ...]  # (year, scope 1+2 t)


def pathway_baseline(report: Report) -> Baseline:
    e = report.energy[report.energy["year"] == LATEST_YEAR].groupby("source")["gwh"].sum() * 1000
    em = report.emissions[report.emissions["scope"].isin(["Scope 1", "Scope 2"])]
    latest = em[em["year"] == LATEST_YEAR].groupby("category")["t"].sum()
    elec = e[ELECTRIC_SOURCES].sum()
    history = em.groupby("year")["t"].sum()
    return Baseline(
        elec_mwh=float(elec),
        re_share=float(e[RENEWABLE_SOURCES].sum() / elec),
        grid_t_per_mwh=float(latest["Purchased electricity"] / e["Grid electricity"]),
        gas_mwh=float(e["Natural gas"]),
        biogas_share=float(e["Biogas"] / (e["Biogas"] + e["Natural gas"])),
        fleet_mwh=float(e["Fleet fuel"]),
        other_t=float(
            latest[["Refrigerant leaks", "Process emissions", "Purchased heat and steam"]].sum()
        ),
        history=tuple(
            zip([int(y) for y in history.index], [float(v) for v in history], strict=True)
        ),
    )


@st.cache_data(max_entries=200, show_spinner=False)
def simulate_pathway(baseline: Baseline, levers: Levers, runs: int = 600) -> pd.DataFrame:
    """Monte Carlo projection of net scope 1+2 emissions (kt) to 2040.

    Uncertain: production growth, grid decarbonization, and how fully each
    lever is delivered.
    """
    rng = np.random.default_rng(42)
    years = np.arange(LATEST_YEAR + 1, NET_ZERO_YEAR + 1)
    t = (years - LATEST_YEAR)[None, :]
    growth = rng.normal(0.022, 0.012, (runs, 1))
    grid_decline = rng.normal(0.035, 0.015, (runs, 1))
    delivery = np.clip(rng.normal(0.9, 0.12, (runs, 1)), 0.45, 1.1)
    efficiency = levers.efficiency / 100 * delivery

    volume = (1 + growth) ** t * (1 - efficiency) ** t

    def ramp(start_value: float, target: float, end_year: int) -> np.ndarray:
        frac = np.clip((years - LATEST_YEAR) / (end_year - LATEST_YEAR), 0, 1)[None, :]
        reached = start_value + (target - start_value) * delivery
        return start_value + (reached - start_value) * frac

    re_target = levers.renewables_2030 / 100
    re_share = ramp(baseline.re_share, re_target, INTERIM_TARGET_YEAR)
    # After 2030 the share keeps closing half the remaining gap by 2040.
    after = np.clip((years - INTERIM_TARGET_YEAR) / (NET_ZERO_YEAR - INTERIM_TARGET_YEAR), 0, 1)[
        None, :
    ]
    re_share = np.minimum(1.0, re_share + (1 - re_share) * 0.5 * after * (re_target >= 0.7))
    ev = ramp(0.2, levers.fleet_ev_2035 / 100, 2035)
    heat = ramp(0.12, levers.heat_electrified_2040 / 100, NET_ZERO_YEAR)

    biogas = ramp(baseline.biogas_share, levers.biogas_2040 / 100, NET_ZERO_YEAR)
    gas = (
        baseline.gas_mwh
        * volume
        * (1 - heat)
        / (1 - 0.12)
        * (1 - biogas)
        / (1 - baseline.biogas_share)
    )
    fleet = baseline.fleet_mwh * volume * (1 - ev) / (1 - 0.2)
    extra_elec = (
        baseline.gas_mwh * volume * (heat - 0.12) / (1 - 0.12) / HEAT_PUMP_COP
        + baseline.fleet_mwh * volume * (ev - 0.2) / (1 - 0.2) / EV_EFFICIENCY
    )
    elec = baseline.elec_mwh * volume + extra_elec
    grid_factor = baseline.grid_t_per_mwh * (1 - grid_decline) ** t
    scope2 = elec * (1 - re_share) * grid_factor
    other = baseline.other_t * volume * 0.97**t
    removals = (
        levers.removals_kt * 1000 * np.clip((years - INTERIM_TARGET_YEAR) / 10, 0, 1)[None, :]
    )
    net = (gas * GAS_FACTOR + fleet * FLEET_FACTOR + scope2 + other - removals) / 1000

    q = np.percentile(net, [10, 25, 50, 75, 90], axis=0)
    projection = pd.DataFrame(
        {
            "year": years,
            "p10": q[0],
            "p25": q[1],
            "Median": q[2],
            "p75": q[3],
            "p90": q[4],
        }
    )
    history = pd.DataFrame(baseline.history, columns=["year", "Reported"])
    history["Reported"] /= 1000
    df = history.merge(projection, on="year", how="outer").sort_values("year")
    # Join the projection to the last reported year so the bands start there.
    last = df["year"] == LATEST_YEAR
    for col in ["p10", "p25", "Median", "p75", "p90"]:
        df.loc[last, col] = df.loc[last, "Reported"]

    base = df.loc[df["year"] == BASELINE_YEAR, "Reported"].iloc[0]
    interim = base * (1 - INTERIM_TARGET_CUT)
    df["Target"] = np.interp(
        df["year"],
        [BASELINE_YEAR, INTERIM_TARGET_YEAR, NET_ZERO_YEAR],
        [base, interim, 0.0],
    )
    df["on_track_2030"] = float((net[:, years == INTERIM_TARGET_YEAR] <= interim).mean())
    df["year"] = df["year"].astype(str)
    return df.reset_index(drop=True)
