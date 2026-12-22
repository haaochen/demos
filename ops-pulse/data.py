"""Mock telemetry and incidents for the Pulse service-health console.

Live metrics are pure functions of time: each value comes from the timestamp
and seeded noise, so every session sees the same numbers, and a chart redrawn
two seconds later only gains points at its right edge. Replace the generators
with queries against your metrics store and incident tool.
"""

from __future__ import annotations

import time
from dataclasses import dataclass
from typing import Literal

import numpy as np
import pandas as pd
import streamlit as st

# The incident API is slow on purpose, so the layout-first loading shows.
# Set it to 0 when you replace the generators with real sources.
SIMULATED_LATENCY_S = 0.8

REGIONS = ("us-east", "eu-west", "ap-south")
REGION_WEIGHT = {"us-east": 1.0, "eu-west": 0.78, "ap-south": 0.46}
# Hours added to UTC for each region's local business day.
REGION_TZ = {"us-east": -5, "eu-west": 1, "ap-south": 5.5}
ERROR_CLASSES = ("4xx", "5xx", "Timeouts")

# Window label -> (seconds shown, seconds between points).
WINDOWS = {"15m": (900, 2), "1h": (3600, 10), "6h": (21600, 60)}
DEFAULT_WINDOW = "15m"

Status = Literal["Operational", "Degraded", "Partial outage"]
StepState = Literal["running", "complete", "error"]


@dataclass(frozen=True)
class Service:
    name: str
    team: str
    tier: int
    rps: float  # Requests per second in us-east at the daily mean
    p99: float  # Milliseconds
    err: float  # Share of failed requests, 0-1
    slo_p99: float  # p99 latency objective in milliseconds


SERVICES = (
    Service("api-gateway", "Edge", 0, 2400, 92, 0.0008, 250),
    Service("auth", "Identity", 0, 1100, 68, 0.0006, 200),
    Service("payments-core", "Payments", 0, 820, 176, 0.0010, 400),
    Service("ledger", "Payments", 0, 640, 138, 0.0004, 350),
    Service("fraud-scoring", "Risk", 0, 760, 118, 0.0012, 300),
    Service("card-issuing", "Cards", 1, 210, 158, 0.0009, 400),
    Service("payouts", "Payments", 1, 140, 212, 0.0011, 500),
    Service("webhooks", "Platform", 1, 520, 246, 0.0015, 600),
    Service("notifications", "Platform", 2, 380, 148, 0.0010, 500),
    Service("search", "Data", 2, 300, 108, 0.0007, 300),
    Service("reporting", "Data", 2, 90, 410, 0.0020, 1200),
    Service("kyc", "Risk", 1, 60, 336, 0.0014, 900),
)
SERVICE_NAMES = tuple(s.name for s in SERVICES)
BY_NAME = {s.name: s for s in SERVICES}
# The platform view's latency objective (the edge p99 customers see).
PLATFORM_SLO_P99 = 300.0
# 30-day availability objective, and the share of the error budget used by
# background errors outside incidents.
SLO_AVAILABILITY = 0.9995
BASELINE_BUDGET_BURN = 0.21


@dataclass(frozen=True)
class Incident:
    id: str
    title: str
    service: str
    region: str
    severity: int  # 1 is the most severe
    started_min_ago: float  # Minutes before the scenario anchor
    duration_min: float | None  # None while the incident is open
    latency_factor: float  # p99 multiplier while the incident is active
    error_factor: float  # Error-rate multiplier while active
    tags: tuple[str, ...]
    commander: str
    impact: str
    budget_burn: float  # Share of the 30-day error budget it consumed
    acknowledged: bool = False
    runbook: tuple[tuple[str, StepState, str], ...] = ()  # (label, state, detail)


INCIDENTS = (
    Incident(
        "INC-2047",
        "Webhook deliveries failing",
        "webhooks",
        "ap-south",
        1,
        23,
        None,
        1.6,
        26.0,
        ("customer-facing", "tls", "third-party"),
        "Priya Raman",
        "38% of webhook deliveries to merchants in ap-south fail with TLS errors.",
        0.19,
        runbook=(
            ("Detected by delivery-success SLO alert", "complete", "Burn rate 14x"),
            ("Paged Platform on-call", "complete", "Acked by the secondary"),
            ("Rolled back the edge proxy config", "error", "Error rate unchanged"),
            ("Rotating the expired intermediate certificate", "running", "ETA 10m"),
        ),
    ),
    Incident(
        "INC-2046",
        "Elevated p99 on authorizations",
        "payments-core",
        "eu-west",
        2,
        41,
        None,
        2.7,
        3.2,
        ("customer-facing", "latency", "database"),
        "Tomás Varga",
        "Card authorizations in eu-west take up to 1.1 s at p99; no failures yet.",
        0.11,
        runbook=(
            ("Detected by p99 latency SLO alert", "complete", "p99 above 400 ms"),
            ("Paged Payments on-call", "complete", "Incident channel opened"),
            ("Found lock contention on the ledger replica", "complete", "pg_locks"),
            ("Failing over reads to the standby replica", "running", "50% shifted"),
        ),
    ),
    Incident(
        "INC-2045",
        "Feature store lag",
        "fraud-scoring",
        "us-east",
        3,
        75,
        None,
        1.25,
        1.4,
        ("internal", "data-freshness"),
        "Ana Okafor",
        "Fraud scores use features up to 6 minutes old; decisions continue.",
        0.02,
        acknowledged=True,
        runbook=(
            ("Detected by feature freshness check", "complete", "Lag 6m"),
            ("Acknowledged by Risk on-call", "complete", "Low customer impact"),
            ("Scaling the stream consumers", "running", "4 of 8 pods ready"),
        ),
    ),
    Incident(
        "INC-2044",
        "Index rebuild slowed queries",
        "search",
        "ap-south",
        3,
        190,
        34,
        2.1,
        1.2,
        ("internal", "latency"),
        "Leo Martin",
        "Dashboard search took up to 2 s while the index rebuilt.",
        0.01,
    ),
    Incident(
        "INC-2043",
        "Token refresh errors after deploy",
        "auth",
        "us-east",
        2,
        372,
        18,
        1.3,
        22.0,
        ("customer-facing", "deploy"),
        "Mei Chen",
        "4% of token refreshes failed until the deploy was rolled back.",
        0.07,
    ),
    Incident(
        "INC-2042",
        "Ledger replica lag",
        "ledger",
        "eu-west",
        3,
        545,
        52,
        1.5,
        1.1,
        ("internal", "database"),
        "Tomás Varga",
        "Balance reads lagged by up to 40 s.",
        0.01,
    ),
    Incident(
        "INC-2041",
        "Rate limiter misconfiguration",
        "api-gateway",
        "us-east",
        2,
        846,
        27,
        1.2,
        9.0,
        ("customer-facing", "config"),
        "Sam Rivera",
        "Some merchants were throttled at 10% of their limit.",
        0.05,
    ),
    Incident(
        "INC-2040",
        "SMS provider timeouts",
        "notifications",
        "eu-west",
        3,
        1150,
        70,
        1.8,
        4.0,
        ("third-party",),
        "Ana Okafor",
        "One-time passcodes by SMS were delayed by up to 2 minutes.",
        0.02,
    ),
    Incident(
        "INC-2039",
        "Bank file upload failed",
        "payouts",
        "ap-south",
        2,
        1320,
        45,
        1.1,
        12.0,
        ("customer-facing", "third-party"),
        "Priya Raman",
        "Same-day payouts slipped to the next banking window.",
        0.04,
    ),
)


@st.cache_resource
def scenario_anchor() -> float:
    """The moment the incident scenario is anchored to, fixed per server.

    Incidents are defined relative to it, so their start times don't drift
    while the app runs.
    """
    return float(int(time.time() // 60) * 60)


def now() -> float:
    return time.time()


# =============================================================================
# Deterministic noise
# =============================================================================


def _hash01(bucket: np.ndarray, salt: int) -> np.ndarray:
    """Uniform values in [0, 1) from integer buckets, the same on every call."""
    x = (bucket.astype(np.uint64) * np.uint64(0x9E3779B1)) ^ np.uint64(
        (salt * 0x85EBCA77) & 0xFFFFFFFF
    )
    x ^= x >> np.uint64(15)
    x *= np.uint64(0x2C1B3C6D)
    x ^= x >> np.uint64(12)
    x *= np.uint64(0x297A2D39)
    x ^= x >> np.uint64(15)
    return (x & np.uint64(0xFFFFFF)).astype(np.float64) / float(0xFFFFFF)


def _smooth_noise(t: np.ndarray, salt: int, period: float) -> np.ndarray:
    """Value noise in [-1, 1] that changes smoothly over ``period`` seconds."""
    position = t / period
    cell = np.floor(position)
    frac = position - cell
    blend = frac * frac * (3 - 2 * frac)
    a = _hash01(cell.astype(np.int64), salt)
    b = _hash01(cell.astype(np.int64) + 1, salt)
    return (a + (b - a) * blend) * 2 - 1


def _diurnal(t: np.ndarray, region: str) -> np.ndarray:
    local_hour = ((t / 3600) + REGION_TZ[region]) % 24
    return 1 + 0.32 * np.sin(2 * np.pi * (local_hour - 9) / 24)


def _incident_factor(
    t: np.ndarray, service: str, region: str, attribute: str
) -> np.ndarray:
    anchor = scenario_anchor()
    factor = np.ones_like(t)
    for inc in INCIDENTS:
        if inc.service != service or inc.region != region:
            continue
        start = anchor - inc.started_min_ago * 60
        end = np.inf if inc.duration_min is None else start + inc.duration_min * 60
        peak = getattr(inc, attribute)
        # Ramp up over two minutes and recover over three.
        onset = np.clip((t - start) / 120, 0, 1)
        recovery = np.clip(1 - (t - end) / 180, 0, 1) if np.isfinite(end) else 1
        jitter = 1 + 0.15 * _smooth_noise(t, int(inc.id[-4:]), 45)
        factor *= 1 + (peak - 1) * onset * recovery * jitter
    return factor


def _signals(service: Service, region: str, t: np.ndarray) -> dict[str, np.ndarray]:
    salt = SERVICE_NAMES.index(service.name) * 31 + REGIONS.index(region) * 7
    load = _diurnal(t, region) * REGION_WEIGHT[region]
    rps = (
        service.rps
        * load
        * (1 + 0.06 * _smooth_noise(t, salt, 20) + 0.03 * _smooth_noise(t, salt, 4))
    )
    p99 = (
        service.p99
        * (1 + 0.12 * (load - 1))
        * (1 + 0.08 * _smooth_noise(t, salt + 1, 30) + 0.05 * _smooth_noise(t, salt, 6))
        * _incident_factor(t, service.name, region, "latency_factor")
    )
    err = (
        service.err
        * (1 + 0.35 * _smooth_noise(t, salt + 2, 25))
        * _incident_factor(t, service.name, region, "error_factor")
    )
    return {"rps": rps, "p99": p99, "err": np.clip(err, 0, 0.9)}


# Latency doesn't average: a slow service dominates the platform's tail. Blend
# p99s with a traffic-weighted power mean, which leans toward the slowest.
_TAIL_POWER = 4


def _tail_blend(weighted_sum: np.ndarray, weights: np.ndarray) -> np.ndarray:
    return (weighted_sum / weights) ** (1 / _TAIL_POWER)


def _times(end: float, window_s: int, step_s: int) -> np.ndarray:
    last = np.floor(end / step_s) * step_s
    return np.arange(last - window_s + step_s, last + step_s, step_s, dtype=float)


def _selection(service: str | None) -> tuple[Service, ...]:
    return SERVICES if service is None else (BY_NAME[service],)


def region_series(
    service: str | None, regions: tuple[str, ...], end: float, window: str
) -> dict[str, pd.DataFrame]:
    """Requests/s, p99 latency, and error rate per region over the window.

    Returns one wide dataframe per metric with a ``time`` column and a column
    per region. Regions outside ``regions`` keep their column with missing
    values, so every region keeps its chart color when the filter changes.
    """
    window_s, step_s = WINDOWS[window]
    t = _times(end, window_s, step_s)
    stamps = pd.to_datetime(t, unit="s", utc=True)
    # Sample at most every 10 seconds and average into the window's points,
    # like a metrics store rolls up raw samples, so long windows stay smooth.
    fine_step = min(step_s, 10)
    fine = _times(end, window_s, fine_step)
    per_point = step_s // fine_step

    def rollup(values: np.ndarray) -> np.ndarray:
        return values.reshape(-1, per_point).mean(axis=1)

    out = {m: pd.DataFrame({"time": stamps}) for m in ("rps", "p99", "err")}
    for region in REGIONS:
        rps = np.zeros_like(t)
        p99_weighted = np.zeros_like(t)
        errors = np.zeros_like(t)
        for svc in _selection(service):
            s = _signals(svc, region, fine)
            svc_rps = rollup(s["rps"])
            rps += svc_rps
            p99_weighted += rollup(s["p99"]) ** _TAIL_POWER * svc_rps
            errors += rollup(s["err"]) * svc_rps
        visible = region in regions
        out["rps"][region] = rps.round(0) if visible else np.nan
        out["p99"][region] = (
            _tail_blend(p99_weighted, rps).round(1) if visible else np.nan
        )
        out["err"][region] = (errors / rps).round(5) if visible else np.nan
    return out


def totals(series: dict[str, pd.DataFrame], regions: tuple[str, ...]) -> pd.DataFrame:
    """Platform totals over time: requests/s summed, p99 and errors blended."""
    rps = series["rps"][list(regions)]
    weights = rps.sum(axis=1)
    return pd.DataFrame(
        {
            "time": series["rps"]["time"],
            "rps": weights,
            "p99": (
                (series["p99"][list(regions)] ** _TAIL_POWER * rps).sum(axis=1)
                / weights
            )
            ** (1 / _TAIL_POWER),
            "err": (series["err"][list(regions)] * rps).sum(axis=1) / weights,
        }
    )


def error_classes(
    service: str | None, regions: tuple[str, ...], end: float, minutes: int = 15
) -> pd.DataFrame:
    """Failed requests per minute, split into 4xx, 5xx, and timeouts."""
    t = _times(end, minutes * 60, 60)
    rows = {c: np.zeros_like(t) for c in ERROR_CLASSES}
    for region in regions:
        for svc in _selection(service):
            s = _signals(svc, region, t)
            failed = s["err"] * s["rps"] * 60
            # Incidents push the mix toward server errors and timeouts.
            severity = np.clip(
                _incident_factor(t, svc.name, region, "error_factor") - 1, 0, 30
            )
            server = np.clip(0.28 + 0.02 * severity, 0, 0.75)
            timeouts = np.clip(0.08 + 0.012 * severity, 0, 0.3)
            rows["5xx"] += failed * server
            rows["Timeouts"] += failed * timeouts
            rows["4xx"] += failed * (1 - server - timeouts)
    frame = pd.DataFrame(rows).round(0)
    frame.insert(0, "minute", pd.to_datetime(t, unit="s", utc=True).strftime("%H:%M"))
    return frame


def latency_grid(
    regions: tuple[str, ...], end: float, window: str, columns: int = 30
) -> pd.DataFrame:
    """p99 latency relative to each service's objective, per time bucket.

    Returns long rows (``bucket``, ``service``, ``p99``, ``ratio``, ``cell``) where
    ``ratio`` is p99 divided by the service's p99 objective.
    """
    window_s, _ = WINDOWS[window]
    # Whole-minute buckets: the labels are HH:MM, and a category axis merges
    # repeated labels into one column.
    step = max(60, window_s // columns)
    t = _times(end, window_s, step)
    labels = pd.to_datetime(t, unit="s", utc=True).strftime("%H:%M")
    frames = []
    for svc in SERVICES:
        rps = np.zeros_like(t)
        weighted = np.zeros_like(t)
        for region in regions:
            s = _signals(svc, region, t)
            rps += s["rps"]
            weighted += s["p99"] ** _TAIL_POWER * s["rps"]
        p99 = _tail_blend(weighted, rps)
        frames.append(
            pd.DataFrame(
                {
                    "bucket": labels,
                    "service": svc.name,
                    "p99": p99.round(0),
                    "ratio": (p99 / svc.slo_p99).round(2),
                    # A unique name per cell: ECharts selects every item that
                    # shares a name, and items are named by their x category.
                    "cell": svc.name + " " + labels,
                }
            )
        )
    return pd.concat(frames, ignore_index=True)


def service_snapshot(regions: tuple[str, ...], end: float) -> pd.DataFrame:
    """Current metrics, a 30-minute p99 trend, and the status of every service."""
    t = _times(end, 1800, 60)
    rows = []
    incidents = open_incidents()
    for svc in SERVICES:
        rps = np.zeros_like(t)
        weighted = np.zeros_like(t)
        errors = np.zeros_like(t)
        for region in regions:
            s = _signals(svc, region, t)
            rps += s["rps"]
            weighted += s["p99"] ** _TAIL_POWER * s["rps"]
            errors += s["err"] * s["rps"]
        p99 = _tail_blend(weighted, rps)
        severities = [
            inc.severity
            for inc in incidents
            if inc.service == svc.name and inc.region in regions
        ]
        rows.append(
            {
                "service": svc.name,
                "team": svc.team,
                "tier": svc.tier,
                "rps": rps[-1],
                "p99": p99[-1],
                "p99_trend": p99.round(0).tolist(),
                "p99_30m_ago": p99[0],
                "err": errors[-1] / rps[-1],
                "slo_p99": svc.slo_p99,
                "status": _status(min(severities) if severities else None),
            }
        )
    return pd.DataFrame(rows)


def _status(severity: int | None) -> Status:
    if severity == 1:
        return "Partial outage"
    if severity == 2:
        return "Degraded"
    return "Operational"


def region_status() -> dict[str, Status]:
    incidents = open_incidents()
    return {
        region: _status(
            min((i.severity for i in incidents if i.region == region), default=None)
        )
        for region in REGIONS
    }


def open_incidents() -> list[Incident]:
    return [i for i in INCIDENTS if i.duration_min is None]


# =============================================================================
# Incident API
# =============================================================================


@st.cache_data(ttl="30s", show_spinner="Loading incidents…")
def load_incidents() -> pd.DataFrame:
    """The incident log for the last 24 hours. Replace with your incident tool."""
    time.sleep(SIMULATED_LATENCY_S)
    anchor = scenario_anchor()
    rows = []
    for inc in INCIDENTS:
        start = pd.Timestamp(anchor - inc.started_min_ago * 60, unit="s", tz="UTC")
        end = (
            None
            if inc.duration_min is None
            else start + pd.Timedelta(minutes=inc.duration_min)
        )
        rows.append(
            {
                "id": inc.id,
                "severity": f"SEV{inc.severity}",
                "title": inc.title,
                "service": inc.service,
                "region": inc.region,
                "started": start,
                "ended": end,
                "status": "Resolved"
                if end is not None
                else ("Acknowledged" if inc.acknowledged else "Firing"),
                "tags": list(inc.tags),
                "budget_burn": inc.budget_burn,
                "commander": inc.commander,
            }
        )
    return pd.DataFrame(rows)


def error_budget(service: str | None) -> dict[str, float]:
    """30-day error budget left and availability, for a service or the platform."""
    incidents = [i for i in INCIDENTS if service is None or i.service == service]
    # A single service has a smaller budget, so each incident burns more of it.
    scale = 1.0 if service is None else 2.2
    burned = BASELINE_BUDGET_BURN + scale * sum(i.budget_burn for i in incidents)
    return {
        "remaining": max(0.0, 1 - burned),
        "availability": 1 - (1 - SLO_AVAILABILITY) * burned,
    }


def incident_metrics(inc_id: str, end: float) -> pd.DataFrame:
    """p99 and error rate of the incident's service and region, last 90 minutes."""
    inc = next(i for i in INCIDENTS if i.id == inc_id)
    anchor = scenario_anchor()
    start = anchor - inc.started_min_ago * 60
    stop = end if inc.duration_min is None else start + inc.duration_min * 60 + 1200
    t = _times(stop, 5400, 30)
    s = _signals(BY_NAME[inc.service], inc.region, t)
    return pd.DataFrame(
        {
            "time": pd.to_datetime(t, unit="s", utc=True),
            "p99": s["p99"].round(0),
            "error_rate": s["err"].round(5),
        }
    )


def incident_by_id(inc_id: str) -> Incident:
    return next(i for i in INCIDENTS if i.id == inc_id)
