"""Seeded mock data and cached loaders for the Lumen product analytics app.

Every loader sleeps for ``SIMULATED_LATENCY_S`` on a cache miss so the
layout-first loading patterns show. Replace the generators with queries
(``st.connection(...).query(..., ttl=...)``) and drop the sleep.
"""

from __future__ import annotations

import time
from dataclasses import dataclass, replace
from datetime import date, timedelta

import numpy as np
import pandas as pd
import streamlit as st

SIMULATED_LATENCY_S = 0.7

PLATFORMS = ["Web", "iOS", "Android"]
PLANS = ["Free", "Pro", "Team"]
COUNTRIES = ["United States", "Germany", "United Kingdom", "India", "Brazil", "Japan"]
FUNNEL_STEPS = [
    "Signed up",
    "Finished onboarding",
    "Created a doc",
    "Invited a teammate",
    "Upgraded to paid",
]

# The data ends yesterday and covers about six months.
END = date.today() - timedelta(days=1)
START = END - timedelta(days=181)
# The onboarding redesign that lifts activation and early retention.
REDESIGN = END - timedelta(days=63)

_PLATFORM_SHARE = {"Web": 0.52, "iOS": 0.29, "Android": 0.19}
_PLAN_SHARE = {"Free": 0.71, "Pro": 0.19, "Team": 0.10}
_COUNTRY_SHARE = {
    "United States": 0.34,
    "Germany": 0.14,
    "United Kingdom": 0.12,
    "India": 0.18,
    "Brazil": 0.12,
    "Japan": 0.10,
}
# WAU and MAU as multiples of trailing DAU. Paid users come back more often.
_WAU_FACTOR = {"Free": 2.35, "Pro": 1.75, "Team": 1.55}
_MAU_FACTOR = {"Free": 4.6, "Pro": 2.7, "Team": 2.2}
_COLLAB_RATE = {"Free": 0.05, "Pro": 0.22, "Team": 0.62}


def _sleep() -> None:
    time.sleep(SIMULATED_LATENCY_S)


# =============================================================================
# Filters
# =============================================================================

DEFAULT_RANGE = (END - timedelta(days=89), END)


@dataclass(frozen=True)
class Filters:
    start: date
    end: date
    platform: str
    plans: tuple[str, ...]
    countries: tuple[str, ...]

    @property
    def platforms(self) -> list[str]:
        return PLATFORMS if self.platform == "All" else [self.platform]

    @property
    def plan_list(self) -> list[str]:
        return list(self.plans) or PLANS

    @property
    def country_list(self) -> list[str]:
        return list(self.countries) or COUNTRIES

    @property
    def days(self) -> int:
        return (self.end - self.start).days + 1

    def describe(self) -> str:
        span = f"{self.start:%b %-d} – {self.end:%b %-d, %Y} ({self.days} days)"
        parts = [
            span,
            "all platforms" if self.platform == "All" else self.platform,
            ", ".join(self.plans) + " plans" if self.plans else "all plans",
        ]
        if self.countries:
            shown = ", ".join(self.countries[:2])
            more = len(self.countries) - 2
            parts.append(shown + (f" +{more}" if more > 0 else ""))
        else:
            parts.append("all countries")
        return " · ".join(parts)


def quick_ranges() -> dict[str, tuple[date, date]]:
    quarter_start = date(END.year, (END.month - 1) // 3 * 3 + 1, 1)
    return {
        "Last 7 days": (END - timedelta(days=6), END),
        "Last 30 days": (END - timedelta(days=29), END),
        "Last 90 days": DEFAULT_RANGE,
        "Quarter to date": (quarter_start, END),
        "All time": (START, END),
    }


def current_filters() -> Filters:
    """Build the filters from the toolbar widgets in the entrypoint."""
    picked = st.session_state.get("range") or DEFAULT_RANGE
    # A range is incomplete while the user picks its end date.
    start, end = (picked[0], picked[1]) if len(picked) == 2 else DEFAULT_RANGE
    return Filters(
        start=start,
        end=end,
        platform=st.session_state.get("platform") or "All",
        plans=tuple(st.session_state.get("plans") or ()),
        countries=tuple(st.session_state.get("countries") or ()),
    )


def previous_period(f: Filters) -> Filters | None:
    """The same filters over the equally long period before, if the data covers it."""
    start = f.start - timedelta(days=f.days)
    if start < START:
        return None
    return replace(f, start=start, end=f.start - timedelta(days=1))


def segment(df: pd.DataFrame, f: Filters, *, plans: bool = True) -> pd.DataFrame:
    mask = df["platform"].isin(f.platforms) & df["country"].isin(f.country_list)
    if plans and "plan" in df.columns:
        mask &= df["plan"].isin(f.plan_list)
    return df[mask]


# =============================================================================
# Usage
# =============================================================================


@st.cache_data(ttl="1h", show_spinner="Loading active users…")
def load_usage() -> pd.DataFrame:
    """Daily active users, WAU, MAU, signups, and collaborative docs per segment."""
    _sleep()
    rng = np.random.default_rng(7)
    days = pd.date_range(START - timedelta(days=35), END, freq="D")
    t = np.arange(len(days))
    growth = 46_000 * (1 + 0.0022 * t) * np.where(days >= pd.Timestamp(REDESIGN), 1.06, 1)
    weekday = days.dayofweek.to_numpy()
    frames = []
    for platform, p_share in _PLATFORM_SHARE.items():
        # Web dips on weekends, mobile holds up.
        weekend = np.where(weekday >= 5, 0.62 if platform == "Web" else 0.93, 1.0)
        for plan, plan_share in _PLAN_SHARE.items():
            for country, c_share in _COUNTRY_SHARE.items():
                base = growth * p_share * plan_share * c_share * weekend
                noise = rng.lognormal(0, 0.035, len(days))
                dau = base * noise
                trailing = pd.Series(dau)
                wau = trailing.rolling(7, min_periods=1).mean() * _WAU_FACTOR[plan]
                mau = trailing.rolling(30, min_periods=1).mean() * _MAU_FACTOR[plan]
                signup_rate = 0.045 if plan == "Free" else 0.012
                signups = rng.poisson(dau * signup_rate)
                collab = rng.poisson(dau * _COLLAB_RATE[plan])
                frames.append(
                    pd.DataFrame(
                        {
                            "date": days,
                            "platform": platform,
                            "plan": plan,
                            "country": country,
                            "dau": dau.round(),
                            "wau": wau.round().to_numpy(),
                            "mau": mau.round().to_numpy(),
                            "signups": signups,
                            "collab_docs": collab,
                        }
                    )
                )
    usage = pd.concat(frames, ignore_index=True)
    return usage[usage["date"] >= pd.Timestamp(START)].reset_index(drop=True)


def daily_totals(usage: pd.DataFrame, f: Filters, start: date, end: date) -> pd.DataFrame:
    rows = segment(usage, f)
    rows = rows[(rows["date"] >= pd.Timestamp(start)) & (rows["date"] <= pd.Timestamp(end))]
    cols = ["dau", "wau", "mau", "signups", "collab_docs"]
    return rows.groupby("date", as_index=False)[cols].sum()


def active_by_platform(usage: pd.DataFrame, f: Filters, smooth: bool) -> pd.DataFrame:
    rows = segment(usage, f)
    # Load a week before the range so the 7-day average is full from day one.
    lead = pd.Timestamp(f.start) - pd.Timedelta(days=6)
    rows = rows[(rows["date"] >= lead) & (rows["date"] <= pd.Timestamp(f.end))]
    wide = rows.pivot_table(index="date", columns="platform", values="dau", aggfunc="sum")
    wide = wide.reindex(columns=[p for p in PLATFORMS if p in wide.columns])
    if smooth:
        wide = wide.rolling(7, min_periods=1).mean().round()
    return wide[wide.index >= pd.Timestamp(f.start)].reset_index()


def breakdown(usage: pd.DataFrame, f: Filters, start: date, end: date) -> pd.DataFrame:
    """Average DAU per plan and platform between ``start`` and ``end``."""
    rows = segment(usage, f)
    rows = rows[(rows["date"] >= pd.Timestamp(start)) & (rows["date"] <= pd.Timestamp(end))]
    avg = (
        rows.pivot_table(index="date", columns=["plan", "platform"], values="dau", aggfunc="sum")
        .mean()
        .unstack("platform")
    )
    avg = avg.reindex(index=[p for p in PLANS if p in avg.index])
    avg = avg.reindex(columns=[p for p in PLATFORMS if p in avg.columns]).fillna(0).round()
    return avg.rename_axis(index="plan", columns=None).reset_index()


def weekly_collab(usage: pd.DataFrame, f: Filters) -> pd.DataFrame:
    rows = segment(usage, f)
    weekly = (
        rows.set_index("date").groupby(pd.Grouper(freq="W-SUN"))["collab_docs"].sum().reset_index()
    )
    # Drop the first and last weeks when they're partial.
    weekly = weekly.iloc[1:]
    if END.weekday() != 6:
        weekly = weekly.iloc[:-1]
    weekly["week"] = weekly["date"].dt.strftime("%b %-d")
    return weekly[["week", "collab_docs"]]


# =============================================================================
# Funnel
# =============================================================================

_STEP_RATES = {
    # Conversion from the previous step, per platform.
    "Web": [0.74, 0.63, 0.41, 0.16],
    "iOS": [0.66, 0.55, 0.29, 0.19],
    "Android": [0.61, 0.51, 0.26, 0.11],
}
_COUNTRY_LIFT = {
    "United States": 1.04,
    "Germany": 1.02,
    "United Kingdom": 1.03,
    "India": 0.9,
    "Brazil": 0.93,
    "Japan": 0.98,
}

DROP_OFF_REASONS = {
    "Finished onboarding": {
        "Skipped the setup tour": 0.34,
        "Email not verified": 0.27,
        "Closed the app during setup": 0.23,
        "Waiting on a workspace invite": 0.16,
    },
    "Created a doc": {
        "Browsed templates only": 0.38,
        "Imported nothing": 0.24,
        "Got stuck in the editor": 0.21,
        "Came back after 7+ days": 0.17,
    },
    "Invited a teammate": {
        "Works solo": 0.46,
        "Teammates already on Lumen": 0.22,
        "Didn't find the share button": 0.19,
        "Privacy concerns": 0.13,
    },
    "Upgraded to paid": {
        "Never hit free plan limits": 0.44,
        "Price": 0.27,
        "Needs SSO (Team plan)": 0.17,
        "Trial ended without a card": 0.12,
    },
}


@st.cache_data(ttl="1h", show_spinner="Loading funnel…")
def load_funnel() -> pd.DataFrame:
    """Users reaching each funnel step, per signup day, platform, and country."""
    _sleep()
    rng = np.random.default_rng(11)
    days = pd.date_range(START, END, freq="D")
    redesign = (days >= pd.Timestamp(REDESIGN)).astype(float)
    frames = []
    for platform, rates in _STEP_RATES.items():
        for country, lift in _COUNTRY_LIFT.items():
            n = rng.poisson(2_100 * _PLATFORM_SHARE[platform] * _COUNTRY_SHARE[country], len(days))
            counts = {FUNNEL_STEPS[0]: n}
            current = n
            for i, rate in enumerate(rates):
                # The redesign lifts onboarding and the first doc.
                boost = 1 + redesign * (0.09 if i == 0 else 0.05 if i == 1 else 0)
                p = np.clip(rate * lift * boost, 0, 0.98)
                current = rng.binomial(current, p)
                counts[FUNNEL_STEPS[i + 1]] = current
            frames.append(
                pd.DataFrame({"date": days, "platform": platform, "country": country, **counts})
            )
    return pd.concat(frames, ignore_index=True)


def funnel_totals(funnel: pd.DataFrame, f: Filters) -> pd.DataFrame:
    rows = segment(funnel, f, plans=False)
    rows = rows[(rows["date"] >= pd.Timestamp(f.start)) & (rows["date"] <= pd.Timestamp(f.end))]
    totals = rows[FUNNEL_STEPS].sum()
    out = pd.DataFrame({"step": FUNNEL_STEPS, "users": totals.to_numpy()})
    out["from_previous"] = out["users"] / out["users"].shift(1)
    out["from_top"] = out["users"] / out["users"].iloc[0]
    return out


def funnel_by(funnel: pd.DataFrame, f: Filters, column: str) -> pd.DataFrame:
    rows = segment(funnel, f, plans=False)
    rows = rows[(rows["date"] >= pd.Timestamp(f.start)) & (rows["date"] <= pd.Timestamp(f.end))]
    return rows.groupby(column)[FUNNEL_STEPS].sum()


def weekly_conversion(funnel: pd.DataFrame, f: Filters) -> pd.DataFrame:
    """Signup-to-paid conversion per signup week and platform."""
    rows = segment(funnel, f, plans=False)
    rows = rows[(rows["date"] >= pd.Timestamp(f.start)) & (rows["date"] <= pd.Timestamp(f.end))]
    week_start = rows["date"] - pd.to_timedelta(rows["date"].dt.dayofweek, unit="D")
    weekly = rows.groupby([week_start.rename("week"), "platform"])[
        [FUNNEL_STEPS[0], FUNNEL_STEPS[-1]]
    ].sum()
    weekly["rate"] = weekly[FUNNEL_STEPS[-1]] / weekly[FUNNEL_STEPS[0]]
    wide = weekly["rate"].unstack("platform")
    return wide.reindex(columns=[p for p in PLATFORMS if p in wide.columns]).reset_index()


@st.cache_data(ttl="1h", show_spinner=False)
def load_time_to_convert() -> pd.DataFrame:
    """Paid conversions by days from signup to upgrade, per platform and country."""
    _sleep()
    rng = np.random.default_rng(5)
    shape = {"Web": 1.6, "iOS": 1.25, "Android": 1.45}
    rows = []
    for platform, k in shape.items():
        for country, share in _COUNTRY_SHARE.items():
            n = int(14_000 * _PLATFORM_SHARE[platform] * share)
            days = np.minimum(rng.gamma(k, 6.5, n).astype(int), 45)
            counts = np.bincount(days, minlength=46)
            rows.extend(
                {"day": d, "platform": platform, "country": country, "conversions": int(c)}
                for d, c in enumerate(counts)
            )
    return pd.DataFrame(rows)


# =============================================================================
# Retention
# =============================================================================

COHORT_WEEKS = 14
_RETENTION_FLOOR = {"Free": 0.17, "Pro": 0.43, "Team": 0.56}
_PLATFORM_RETENTION = {"Web": 1.0, "iOS": 1.07, "Android": 0.92}


@st.cache_data(ttl="1h", show_spinner="Loading cohorts…")
def load_retention() -> pd.DataFrame:
    """Weekly signup cohorts and the users still active N weeks later."""
    _sleep()
    rng = np.random.default_rng(3)
    last_monday = END - timedelta(days=END.weekday())
    cohorts = [last_monday - timedelta(weeks=COHORT_WEEKS - 1 - i) for i in range(COHORT_WEEKS)]
    rows = []
    for ci, cohort in enumerate(cohorts):
        observed = COHORT_WEEKS - ci
        improved = 1.08 if cohort >= REDESIGN else 1.0
        for platform, p_lift in _PLATFORM_RETENTION.items():
            for plan, floor in _RETENTION_FLOOR.items():
                for country, c_share in _COUNTRY_SHARE.items():
                    size = rng.poisson(
                        9_800 * _PLATFORM_SHARE[platform] * _PLAN_SHARE[plan] * c_share
                    )
                    for week in range(observed):
                        if week == 0:
                            retained = size
                        else:
                            curve = floor + (1 - floor) * np.exp(-week / 1.9)
                            p = np.clip(curve * p_lift * improved, 0, 1)
                            retained = rng.binomial(size, p)
                        rows.append((cohort, week, platform, plan, country, size, retained))
    return pd.DataFrame(
        rows,
        columns=["cohort", "week", "platform", "plan", "country", "size", "users"],
    )


def cohort_table(retention: pd.DataFrame, f: Filters) -> pd.DataFrame:
    """One row per cohort and week, with users and the retained share."""
    rows = segment(retention, f)
    table = rows.groupby(["cohort", "week"], as_index=False)[["size", "users"]].sum()
    table["rate"] = table["users"] / table["size"]
    table["cohort_label"] = pd.to_datetime(table["cohort"]).dt.strftime("%b %-d")
    table["week_label"] = "W" + table["week"].astype(str)
    return table


# =============================================================================
# Features
# =============================================================================

FEATURES = [
    # name, tags, status, launched (days ago), adoption, uses per user, trend slope
    ("Docs editor", ["Editor"], "GA", 900, 0.93, 21.0, 0.00),
    ("Comments", ["Collaboration"], "GA", 700, 0.61, 7.8, 0.01),
    ("Live cursors", ["Collaboration"], "GA", 420, 0.48, 11.5, 0.02),
    ("Templates", ["Editor"], "GA", 600, 0.39, 2.4, -0.01),
    ("AI assist", ["AI", "Editor"], "Beta", 63, 0.27, 9.6, 0.09),
    ("AI summaries", ["AI"], "New", 21, 0.12, 3.1, 0.16),
    ("Slack sync", ["Integrations"], "GA", 380, 0.22, 5.2, 0.01),
    ("GitHub embeds", ["Integrations"], "GA", 300, 0.09, 6.4, 0.00),
    ("Offline mode", ["Mobile"], "GA", 260, 0.18, 3.7, 0.01),
    ("Voice notes", ["Mobile", "AI"], "Beta", 110, 0.07, 2.2, 0.05),
    ("Version history", ["Editor"], "GA", 800, 0.31, 1.6, -0.02),
    ("Tasks", ["Collaboration"], "GA", 340, 0.35, 8.9, 0.03),
    ("Whiteboards", ["Collaboration", "Editor"], "Beta", 150, 0.14, 12.8, 0.06),
    ("Calendar sync", ["Integrations"], "GA", 510, 0.11, 1.9, -0.03),
]
FEATURE_TAGS = ["Editor", "Collaboration", "AI", "Integrations", "Mobile"]
_PLATFORM_FEATURE_LIFT = {
    "Mobile": {"Web": 0.35, "iOS": 1.7, "Android": 1.6},
    "Integrations": {"Web": 1.3, "iOS": 0.5, "Android": 0.45},
}
_PLAN_FEATURE_LIFT = {"Free": 0.78, "Pro": 1.25, "Team": 1.45}


@st.cache_data(ttl="1h", show_spinner="Loading feature usage…")
def load_feature_usage() -> pd.DataFrame:
    """Weekly users and uses per feature, platform, plan, and country (8 weeks)."""
    _sleep()
    rng = np.random.default_rng(19)
    usage = load_usage()
    weeks = pd.date_range(end=pd.Timestamp(END), periods=8, freq="7D")
    wau = (
        usage[usage["date"].isin(weeks)]
        .groupby(["date", "platform", "plan", "country"])["wau"]
        .sum()
    )
    rows = []
    for name, tags, _status, launched, adoption, uses, slope in FEATURES:
        tag_lift = _PLATFORM_FEATURE_LIFT.get(tags[0], {})
        launch = pd.Timestamp(END - timedelta(days=launched))
        for week, platform, plan, country, users in wau.reset_index().itertuples(index=False):
            w = list(weeks).index(week)
            # Features launched within the window ramp up from their launch week.
            trend = max(1 + slope * (w - 7), 0.15) if week >= launch else 0
            share = adoption * tag_lift.get(platform, 1.0) * _PLAN_FEATURE_LIFT[plan]
            share = min(share * trend * rng.lognormal(0, 0.04), 0.98)
            feature_users = rng.binomial(int(users), share) if share > 0 else 0
            rows.append(
                (
                    name,
                    week,
                    platform,
                    plan,
                    country,
                    int(users),
                    feature_users,
                    feature_users * uses * rng.lognormal(0, 0.05),
                )
            )
    return pd.DataFrame(
        rows,
        columns=[
            "feature",
            "week",
            "platform",
            "plan",
            "country",
            "wau",
            "users",
            "uses",
        ],
    )


def feature_summary(feature_usage: pd.DataFrame, f: Filters) -> pd.DataFrame:
    """One row per feature: adoption, weekly users, engagement, and trend."""
    rows = segment(feature_usage, f)
    weekly = rows.groupby(["feature", "week"], as_index=False)[["wau", "users", "uses"]].sum()
    weekly["adoption"] = weekly["users"] / weekly["wau"]
    latest = weekly[weekly["week"] == weekly["week"].max()].set_index("feature")
    trend = weekly.sort_values("week").groupby("feature")["users"].apply(list)
    meta = pd.DataFrame(
        [
            {
                "feature": name,
                "tags": tags,
                "area": tags[0],
                "status": status,
                "launched": END - timedelta(days=launched),
            }
            for name, tags, status, launched, *_ in FEATURES
        ]
    ).set_index("feature")
    summary = meta.join(latest[["adoption", "users", "uses"]])
    summary["engagement"] = summary["uses"] / summary["users"]
    summary["trend"] = trend
    first = weekly.sort_values("week").groupby("feature")["users"].first()
    # Features launched inside the 8-week window have no baseline.
    summary["change"] = (summary["users"] / first.where(first > 0)) - 1
    return summary.reset_index()


def feature_detail(feature_usage: pd.DataFrame, f: Filters, feature: str) -> pd.DataFrame:
    rows = segment(feature_usage, f)
    rows = rows[rows["feature"] == feature]
    weekly = rows.groupby(["week", "platform"])["users"].sum().unstack("platform")
    weekly = weekly.reindex(columns=[p for p in PLATFORMS if p in weekly.columns])
    weekly = weekly.reset_index()
    weekly["week"] = weekly["week"].dt.strftime("%b %-d")
    return weekly


def feature_by_plan(feature_usage: pd.DataFrame, f: Filters, feature: str) -> pd.DataFrame:
    rows = segment(feature_usage, f)
    rows = rows[(rows["feature"] == feature) & (rows["week"] == rows["week"].max())]
    by_plan = rows.groupby("plan")[["users", "wau"]].sum()
    by_plan["adoption"] = by_plan["users"] / by_plan["wau"]
    return by_plan.reindex([p for p in PLANS if p in by_plan.index]).reset_index()


# Adoption each recent launch should reach in its first quarter.
LAUNCH_TARGETS = {"AI summaries": 0.2, "AI assist": 0.22, "Voice notes": 0.1, "Whiteboards": 0.12}


def recent_launches(summary: pd.DataFrame) -> pd.DataFrame:
    launches = summary[summary["feature"].isin(list(LAUNCH_TARGETS))].copy()
    launches["target"] = launches["feature"].map(LAUNCH_TARGETS)
    return launches.sort_values("launched", ascending=False)[
        ["feature", "status", "launched", "adoption", "target"]
    ]
