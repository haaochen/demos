"""Synthetic freight network for the Atlas control tower, plus cached loaders.

Replace ``load_shipments`` with a query against your TMS or data warehouse,
for example ``st.connection("snowflake").query(..., ttl="10m")``. Everything
else derives from that one dataframe.
"""

from __future__ import annotations

import time
from dataclasses import dataclass
from datetime import date, datetime, timedelta

import numpy as np
import pandas as pd
import streamlit as st

# Loaders sleep this long on a cache miss so the layout-first loading shows.
# Set it to 0 when you swap in a real data source.
SIMULATED_LATENCY_S = 0.8

HISTORY_DAYS = 60
# Every metric is "as of" this hour of the current day, so the mock data is
# stable for the whole day.
SNAPSHOT_HOUR = 14
ON_TIME_TARGET = 0.9

# Hub -> (latitude, longitude, share of volume).
HUBS: dict[str, tuple[float, float, float]] = {
    "Rotterdam": (51.9244, 4.4777, 0.21),
    "Hamburg": (53.5511, 9.9937, 0.17),
    "Antwerp": (51.2194, 4.4025, 0.11),
    "Duisburg": (51.4344, 6.7623, 0.13),
    "Lyon": (45.7640, 4.8357, 0.09),
    "Milan": (45.4642, 9.1900, 0.11),
    "Barcelona": (41.3874, 2.1686, 0.08),
    "Warsaw": (52.2297, 21.0122, 0.10),
}

DESTINATIONS: dict[str, tuple[float, float]] = {
    "Amsterdam": (52.3676, 4.9041),
    "Berlin": (52.5200, 13.4050),
    "Bordeaux": (44.8378, -0.5792),
    "Brussels": (50.8503, 4.3517),
    "Budapest": (47.4979, 19.0402),
    "Copenhagen": (55.6761, 12.5683),
    "Frankfurt": (50.1109, 8.6821),
    "Gdańsk": (54.3520, 18.6466),
    "Kraków": (50.0647, 19.9450),
    "Lisbon": (38.7223, -9.1393),
    "Madrid": (40.4168, -3.7038),
    "Marseille": (43.2965, 5.3698),
    "Munich": (48.1351, 11.5820),
    "Paris": (48.8566, 2.3522),
    "Prague": (50.0755, 14.4378),
    "Rome": (41.9028, 12.4964),
    "Stockholm": (59.3293, 18.0686),
    "Valencia": (39.4699, -0.3763),
    "Vienna": (48.2082, 16.3738),
    "Vilnius": (54.6872, 25.2797),
    "Zurich": (47.3769, 8.5417),
}

# Hub -> destinations it serves.
LANES: dict[str, list[str]] = {
    "Rotterdam": ["Amsterdam", "Berlin", "Paris", "Frankfurt", "Copenhagen", "Munich"],
    "Hamburg": ["Berlin", "Copenhagen", "Stockholm", "Prague", "Gdańsk", "Amsterdam"],
    "Antwerp": ["Paris", "Brussels", "Frankfurt", "Bordeaux", "Zurich"],
    "Duisburg": ["Frankfurt", "Munich", "Prague", "Vienna", "Zurich", "Paris"],
    "Lyon": ["Paris", "Marseille", "Zurich", "Bordeaux", "Madrid"],
    "Milan": ["Zurich", "Munich", "Vienna", "Rome", "Marseille"],
    "Barcelona": ["Madrid", "Valencia", "Lisbon", "Marseille", "Bordeaux"],
    "Warsaw": ["Berlin", "Kraków", "Gdańsk", "Vilnius", "Prague", "Budapest"],
}

CARRIERS = ["Nordline", "Velo Freight", "Transalp", "Kestrel", "Brightway"]
# Carrier -> (chance of an incident, transit-time noise).
CARRIER_PROFILE: dict[str, tuple[float, float]] = {
    "Nordline": (0.04, 0.07),
    "Velo Freight": (0.07, 0.10),
    "Transalp": (0.08, 0.09),
    "Kestrel": (0.03, 0.05),
    "Brightway": (0.12, 0.13),
}
# Hub -> carrier weights, in CARRIERS order.
HUB_CARRIERS: dict[str, list[float]] = {
    "Rotterdam": [0.40, 0.25, 0.00, 0.20, 0.15],
    "Hamburg": [0.45, 0.20, 0.00, 0.20, 0.15],
    "Antwerp": [0.25, 0.35, 0.05, 0.15, 0.20],
    "Duisburg": [0.20, 0.30, 0.15, 0.20, 0.15],
    "Lyon": [0.05, 0.25, 0.45, 0.10, 0.15],
    "Milan": [0.05, 0.20, 0.50, 0.10, 0.15],
    "Barcelona": [0.05, 0.40, 0.20, 0.10, 0.25],
    "Warsaw": [0.25, 0.25, 0.00, 0.25, 0.25],
}

STATUSES = ["On time", "Late", "In transit", "Delayed"]
EXCEPTION_STATUSES = ["Late", "Delayed"]
MODES = ["FTL", "LTL"]
MODE_LABELS = {"FTL": "Full truckload", "LTL": "Part load"}
ISSUES = ["Weather", "Customs", "Capacity", "Breakdown", "Address", "Strike", "Traffic"]
CUSTOMERS = [
    "Lumen Retail",
    "Okto Foods",
    "Brava Home",
    "Ferro Auto Parts",
    "Kinto Pharma",
    "Nordic Brew Co.",
    "Pallas Fashion",
    "Quanta Electronics",
    "Riva Beverages",
    "Solace Health",
    "Tessel Furniture",
    "Verde Garden",
]


def snapshot_time(today: date | None = None) -> datetime:
    """The "now" every metric is measured at."""
    return datetime.combine(today or date.today(), datetime.min.time()) + timedelta(
        hours=SNAPSHOT_HOUR
    )


def _distance_km(
    lat1: np.ndarray, lon1: np.ndarray, lat2: np.ndarray, lon2: np.ndarray
) -> np.ndarray:
    lat1, lon1, lat2, lon2 = map(np.radians, (lat1, lon1, lat2, lon2))
    a = (
        np.sin((lat2 - lat1) / 2) ** 2
        + np.cos(lat1) * np.cos(lat2) * np.sin((lon2 - lon1) / 2) ** 2
    )
    # Road distance is about 25% longer than the great circle.
    return 6371 * 2 * np.arcsin(np.sqrt(a)) * 1.25


@st.cache_data(ttl="10m", show_spinner="Loading shipments…")
def load_shipments(today: date) -> pd.DataFrame:
    """Every shipment picked up in the last ``HISTORY_DAYS`` days."""
    time.sleep(SIMULATED_LATENCY_S)
    rng = np.random.default_rng(today.toordinal() % 97)
    now = snapshot_time(today)
    first_day = now.replace(hour=0) - timedelta(days=HISTORY_DAYS - 1)

    frames = []
    for offset in range(HISTORY_DAYS):
        day = first_day + timedelta(days=offset)
        weekday_factor = 0.45 if day.weekday() >= 5 else 1.0
        count = int(rng.poisson(190 * weekday_factor))
        hubs = rng.choice(list(HUBS), size=count, p=[h[2] for h in HUBS.values()])
        hours = rng.uniform(5, 21, size=count)
        frames.append(
            pd.DataFrame(
                {
                    "hub": hubs,
                    "picked_up": [
                        day + timedelta(minutes=round(h * 60)) for h in hours
                    ],
                }
            )
        )
    df = pd.concat(frames, ignore_index=True).sort_values("picked_up")
    df = df[df["picked_up"] <= now].reset_index(drop=True)
    n = len(df)

    df["destination"] = [rng.choice(LANES[h]) for h in df["hub"]]
    df["carrier"] = [rng.choice(CARRIERS, p=HUB_CARRIERS[h]) for h in df["hub"]]
    df["mode"] = rng.choice(MODES, size=n, p=[0.35, 0.65])
    df["customer"] = rng.choice(CUSTOMERS, size=n)
    df["pallets"] = np.where(
        df["mode"] == "FTL", rng.integers(22, 34, n), rng.integers(1, 12, n)
    )

    hub_lat = df["hub"].map(lambda h: HUBS[h][0]).to_numpy()
    hub_lon = df["hub"].map(lambda h: HUBS[h][1]).to_numpy()
    dst_lat = df["destination"].map(lambda d: DESTINATIONS[d][0]).to_numpy()
    dst_lon = df["destination"].map(lambda d: DESTINATIONS[d][1]).to_numpy()
    df["distance_km"] = _distance_km(hub_lat, hub_lon, dst_lat, dst_lon).round()

    # Plan: linehaul at 64 km/h plus handling; LTL waits for consolidation.
    handling = np.where(df["mode"] == "FTL", 6.0, 16.0)
    planned = df["distance_km"] / 64 + handling
    df["promised"] = df["picked_up"] + pd.to_timedelta(np.ceil(planned + 3), unit="h")

    incident_chance = df["carrier"].map(lambda c: CARRIER_PROFILE[c][0]).to_numpy()
    noise = df["carrier"].map(lambda c: CARRIER_PROFILE[c][1]).to_numpy()
    # Alpine and Baltic lanes get more weather trouble in December.
    winter = df["destination"].isin(["Zurich", "Munich", "Vienna", "Stockholm"]) | df[
        "hub"
    ].isin(["Milan"])
    incident_chance += np.where(winter, 0.05, 0.0)
    has_issue = rng.random(n) < incident_chance
    issue_delay = np.where(has_issue, rng.gamma(2.4, 8.0, n), 0.0)
    actual = planned * rng.lognormal(0, noise) + issue_delay
    df["eta"] = (df["picked_up"] + pd.to_timedelta(actual, unit="h")).dt.round("min")

    tags: list[list[str]] = []
    for issue, w in zip(has_issue, winter, strict=True):
        if not issue:
            tags.append([])
            continue
        weights = np.array([3 if w else 1, 1, 1.5, 1, 0.8, 0.4, 1.6])
        size = 1 if rng.random() < 0.7 else 2
        tags.append(
            list(
                rng.choice(ISSUES, size=size, replace=False, p=weights / weights.sum())
            )
        )
    df["issues"] = tags

    delivered = df["eta"] <= now
    df["delivered"] = df["eta"].where(delivered)
    late = df["eta"] > df["promised"]
    df["status"] = np.select(
        [delivered & ~late, delivered & late, ~delivered & ~late],
        ["On time", "Late", "In transit"],
        default="Delayed",
    )
    # Late arrivals without a logged incident are almost always traffic.
    df["issues"] = [
        ["Traffic"] if is_late and not issues else issues
        for is_late, issues in zip(late, df["issues"], strict=True)
    ]
    df["transit_h"] = (df["eta"] - df["picked_up"]).dt.total_seconds() / 3600
    df["delay_h"] = (df["eta"] - df["promised"]).dt.total_seconds() / 3600
    df["shipment_id"] = [f"ATL-{248_000 + i}" for i in range(n)]
    return df[
        [
            "shipment_id",
            "hub",
            "destination",
            "carrier",
            "mode",
            "customer",
            "pallets",
            "distance_km",
            "picked_up",
            "promised",
            "eta",
            "delivered",
            "status",
            "issues",
            "transit_h",
            "delay_h",
        ]
    ]


# =============================================================================
# Filters
# =============================================================================


@dataclass(frozen=True)
class Scope:
    """What the map selection narrows the page to: one hub or one lane."""

    hub: str
    destination: str | None = None

    def label(self) -> str:
        return f"{self.hub} → {self.destination}" if self.destination else self.hub


@dataclass(frozen=True)
class Filters:
    start: date
    end: date
    carriers: tuple[str, ...]
    statuses: tuple[str, ...]
    modes: tuple[str, ...]
    scope: Scope | None

    @property
    def days(self) -> int:
        return (self.end - self.start).days + 1

    def describe(self) -> str:
        parts = [
            f"{self.start:%b %-d} – {self.end:%b %-d} ({self.days} days)",
            _describe(self.carriers, CARRIERS, "carriers"),
            _describe(self.statuses, STATUSES, "statuses"),
            _describe(
                tuple(MODE_LABELS[m] for m in self.modes),
                list(MODE_LABELS.values()),
                "modes",
            ),
        ]
        if self.scope:
            parts.append(self.scope.label())
        return " · ".join(parts)


def _describe(selected: tuple[str, ...], options: list[str], noun: str) -> str:
    if not selected or set(selected) == set(options):
        return f"All {noun}"
    return ", ".join(selected)


def apply_filters(
    df: pd.DataFrame, filters: Filters, *, scope: bool = True, dates: bool = True
) -> pd.DataFrame:
    """Rows matching the filters. Empty multi-selects mean "all"."""
    mask = pd.Series(True, index=df.index)
    if dates:
        day = df["picked_up"].dt.date
        mask &= (day >= filters.start) & (day <= filters.end)
    if filters.carriers:
        mask &= df["carrier"].isin(filters.carriers)
    if filters.statuses:
        mask &= df["status"].isin(filters.statuses)
    if filters.modes:
        mask &= df["mode"].isin(filters.modes)
    if scope and filters.scope:
        mask &= df["hub"] == filters.scope.hub
        if filters.scope.destination:
            mask &= df["destination"] == filters.scope.destination
    return df[mask]


# =============================================================================
# Aggregations
# =============================================================================


def on_time_rate(df: pd.DataFrame) -> float | None:
    done = df[df["delivered"].notna()]
    return float((done["status"] == "On time").mean()) if len(done) else None


def open_at(df: pd.DataFrame, at: datetime) -> pd.DataFrame:
    """Shipments on the road at ``at`` (picked up, not yet arrived)."""
    return df[(df["picked_up"] <= at) & (df["eta"] > at)]


def daily_kpis(df: pd.DataFrame, start: date, end: date) -> pd.DataFrame:
    """One row per day: on-time rate, open and delayed shipments, transit hours."""
    rows = []
    for day in pd.date_range(start, end, freq="D"):
        at = day.to_pydatetime() + timedelta(hours=SNAPSHOT_HOUR)
        picked = df[df["picked_up"].dt.date == day.date()]
        arrived = df[df["delivered"].dt.date == day.date()]
        on_road = open_at(df, at)
        rows.append(
            {
                "day": day,
                "on_time": on_time_rate(arrived),
                "in_transit": len(on_road),
                "delayed": int((on_road["promised"] < at).sum()),
                "transit_h": arrived["transit_h"].mean() if len(arrived) else None,
                "picked_up": len(picked),
            }
        )
    return pd.DataFrame(rows)


def _performance(df: pd.DataFrame, by: list[str]) -> pd.DataFrame:
    """Volume, on-time rate (of delivered), delays, and transit time per group."""
    delivered = df["delivered"].notna()
    return pd.DataFrame(
        {
            "shipments": df.groupby(by).size(),
            # Undelivered rows are NaN, so the mean covers delivered ones only.
            "on_time": (df["status"] == "On time")
            .astype(float)
            .where(delivered)
            .groupby([df[col] for col in by])
            .mean(),
            "delayed": (df["status"] == "Delayed")
            .groupby([df[col] for col in by])
            .sum(),
            "transit_h": df["transit_h"]
            .where(delivered)
            .groupby([df[col] for col in by])
            .mean(),
        }
    )


def _fill_counts(table: pd.DataFrame) -> pd.DataFrame:
    table["shipments"] = table["shipments"].fillna(0).astype(int)
    table["delayed"] = table["delayed"].fillna(0).astype(int)
    return table.reset_index()


def hub_table(df: pd.DataFrame) -> pd.DataFrame:
    """Per-hub volume and performance, in the fixed ``HUBS`` order."""
    table = _performance(df, ["hub"]).reindex(pd.Index(list(HUBS), name="hub"))
    return _fill_counts(table)


def lane_table(df: pd.DataFrame) -> pd.DataFrame:
    """Per-lane volume and performance for every lane in ``LANES``.

    The row order never changes, so map selections keep pointing at the same
    lane when filters change the volumes.
    """
    index = pd.MultiIndex.from_tuples(
        [(hub, dest) for hub, dests in LANES.items() for dest in dests],
        names=["hub", "destination"],
    )
    return _fill_counts(_performance(df, ["hub", "destination"]).reindex(index))


def exceptions(df: pd.DataFrame, now: datetime) -> pd.DataFrame:
    """Late and delayed shipments, worst first, with their ETA progress."""
    ex = df[df["status"].isin(EXCEPTION_STATUSES)].copy()
    planned = (ex["eta"] - ex["picked_up"]).dt.total_seconds()
    elapsed = (pd.Timestamp(now) - ex["picked_up"]).dt.total_seconds()
    ex["progress"] = (elapsed / planned).clip(0, 1)
    ex["lane"] = ex["hub"] + " → " + ex["destination"]
    return ex.sort_values(["status", "delay_h"], ascending=[True, False])


def journey(shipment: pd.Series, now: datetime) -> list[dict]:
    """Scan events for one shipment, generated from its ID."""
    rng = np.random.default_rng(int(shipment["shipment_id"].split("-")[1]))
    start: datetime = shipment["picked_up"].to_pydatetime()
    eta: datetime = shipment["eta"].to_pydatetime()
    total = (eta - start).total_seconds() / 3600
    events = [
        ("Picked up", f"{shipment['hub']} hub · {shipment['pallets']} pallets", 0.0),
        ("Departed hub", f"Linehaul by {shipment['carrier']}", rng.uniform(0.04, 0.1)),
        (
            "Checkpoint",
            f"{shipment['distance_km'] * rng.uniform(0.4, 0.6):,.0f} km driven",
            rng.uniform(0.4, 0.55),
        ),
        ("Arrived at depot", f"{shipment['destination']} cross-dock", 0.86),
        ("Out for delivery", shipment["customer"], 0.93),
        ("Delivered", f"Signed by {shipment['customer']}", 1.0),
    ]
    result = []
    for label, detail, share in events:
        at = start + timedelta(hours=total * share)
        result.append({"label": label, "detail": detail, "at": at, "done": at <= now})
    issues = shipment["issues"]
    if len(issues):
        # The incident happens on the linehaul, before the promised time.
        promised: datetime = shipment["promised"].to_pydatetime()
        incident_at = start + (promised - start) * 0.7
        result.append(
            {
                "label": f"Incident: {issues[0].lower()}",
                "detail": f"{max(shipment['delay_h'], 1):.0f} h behind the promise",
                "at": incident_at,
                "done": incident_at <= now,
                "issue": True,
            }
        )
    return sorted(result, key=lambda event: event["at"])
