"""Card menus, drawers, and dialogs shared by the Lumen pages."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import pandas as pd
import streamlit as st

import charts
import data


@dataclass(frozen=True)
class Theme:
    """Colors of the active theme mode that charts need as role colors."""

    palette: tuple[str, ...]
    surface: str
    gray: str
    text: str

    def platform(self, name: str) -> str:
        """The fixed palette color of a platform, whatever the filter leaves."""
        return self.palette[data.PLATFORMS.index(name)]


def theme() -> Theme:
    mode = st.context.theme.type or "light"

    def option(name: str) -> Any:
        return st.get_option(f"theme.{mode}.{name}")

    return Theme(
        palette=tuple(option("chartCategoricalColors")),
        surface=str(option("backgroundColor")),
        gray=str(option("grayColor")),
        text=str(option("textColor")),
    )


# =============================================================================
# Definitions ("What's measured")
# =============================================================================


@dataclass(frozen=True)
class Definition:
    title: str
    measures: str
    source: str
    sql: str


DEFINITIONS = {
    "active_users": Definition(
        "Active users",
        "A user is **active** on a day when they open a doc, edit, or comment "
        "on any platform. Users count once per platform they used.",
        "events.app_sessions",
        "select date, platform, count(distinct user_id) as dau\n"
        "from events.app_sessions\n"
        "where event in ('doc_open', 'edit', 'comment')\n"
        "group by 1, 2",
    ),
    "north_star": Definition(
        "Weekly collaborative docs",
        "Docs that **two or more people** edited in the same week. It's Lumen's "
        "north star: teams that co-edit retain 3× better than solo users.",
        "marts.doc_weekly_editors",
        "select week, count(*) as collaborative_docs\n"
        "from marts.doc_weekly_editors\n"
        "where editor_count >= 2\n"
        "group by 1",
    ),
    "funnel": Definition(
        "Activation funnel",
        "Users who **signed up** in the period and reached each step afterwards. "
        "Steps are ordered: a user counts at a step only if they reached all "
        "earlier steps.",
        "marts.activation_funnel",
        "select signup_date, platform, country,\n"
        "       count(*) filter (where step >= 1) as onboarded, ...\n"
        "from marts.activation_funnel\n"
        "group by 1, 2, 3",
    ),
    "retention": Definition(
        "Weekly retention",
        "Each row is a **signup cohort** (the week users signed up). A cell is the "
        "share of that cohort active N weeks later. W0 is the signup week.",
        "marts.cohort_retention",
        "select cohort_week, weeks_since_signup, retained_users, cohort_size\n"
        "from marts.cohort_retention",
    ),
    "features": Definition(
        "Feature adoption",
        "**Adoption** is the share of weekly active users who used a feature that "
        "week. **Engagement** is uses per adopting user per week.",
        "marts.feature_usage_weekly",
        "select feature, week, count(distinct user_id) as users, count(*) as uses\n"
        "from events.feature_events\n"
        "group by 1, 2",
    ),
}


@st.dialog("What's measured", position="right", icon=":material/menu_book:")
def definition_drawer(key: str) -> None:
    definition = DEFINITIONS[key]
    st.markdown(f"**{definition.title}** :green-badge[:material/verified: Certified]")
    st.markdown(definition.measures)
    st.table(
        {
            ":material/database: Source": f"`{definition.source}`",
            ":material/schedule: Refresh": "Hourly",
            ":material/group: Owner": "Growth analytics",
        },
        border="horizontal",
        width="content",
        alt=f"Source, refresh schedule, and owner of {definition.title}",
    )
    st.code(definition.sql, language="sql")


def card_menu(slot: Any, definition: str, toggles: dict[str, str] | None = None) -> None:
    """A ⋮ menu with "What's measured" and optional on/off chart options.

    ``toggles`` maps Session State keys to option labels. Picking an option
    flips its key in the callback, so the card reads the new value when it
    redraws.
    """
    toggles = toggles or {}
    labels = {
        key: (
            ":material/check_box:"
            if st.session_state.get(key)
            else ":material/check_box_outline_blank:"
        )
        + f" {label}"
        for key, label in toggles.items()
    }
    what = ":material/menu_book: What's measured"
    menu_key = f"menu_{definition}"

    def on_pick() -> None:
        picked = st.session_state[menu_key]
        if picked == what:
            definition_drawer(definition)
        for key, label in labels.items():
            if picked == label:
                st.session_state[key] = not st.session_state.get(key)

    slot.menu_button(
        ":material/more_vert:",
        [what, *labels.values()],
        key=menu_key,
        type="tertiary",
        help="More options",
        on_click=on_pick,
    )


# =============================================================================
# Funnel step drawer
# =============================================================================


@st.dialog("Funnel step", position="right", width=560, icon=":material/filter_alt:")
def step_drawer(index: int, filters: data.Filters) -> None:
    funnel = data.load_funnel()
    totals = data.funnel_totals(funnel, filters)
    step = data.FUNNEL_STEPS[index]
    row = totals.iloc[index]
    st.markdown(f"**{index + 1}. {step}**")
    st.caption(filters.describe())

    with st.container(horizontal=True):
        st.metric("Reached this step", charts.compact(row.users), border=True)
        if index > 0:
            lost = totals.iloc[index - 1].users - row.users
            st.metric(
                "From previous step",
                f"{row.from_previous:.0%}",
                border=True,
            )
            st.metric("Lost at this step", charts.compact(lost), border=True)
        else:
            st.metric("Of all signups", "100%", border=True)

    if index > 0:
        lost = totals.iloc[index - 1].users - row.users
        reasons = pd.DataFrame(
            {
                "reason": list(data.DROP_OFF_REASONS[step]),
                "users": [round(lost * s) for s in data.DROP_OFF_REASONS[step].values()],
            }
        )
        st.markdown("**Why users stopped**")
        st.caption(f"Exit survey and session signals for users who didn't reach “{step}”")
        st.echarts_chart(
            charts.drop_off(reasons),
            height=40 + 36 * len(reasons),
            alt=f"Top reason for not reaching {step}: {reasons.iloc[0].reason}",
        )

    st.markdown("**By segment**")
    previous = data.FUNNEL_STEPS[max(index - 1, 0)]
    rows = []
    for column in ("platform", "country"):
        grouped = data.funnel_by(funnel, filters, column)
        for name, counts in grouped.iterrows():
            rate = (
                counts[step] / counts[previous] if index > 0 else counts[step] / grouped[step].sum()
            )
            rows.append(
                {
                    "segment": name,
                    "kind": column.title(),
                    "users": counts[step],
                    "rate": rate,
                }
            )
    # Best-converting segments first within platforms and countries.
    segments = pd.DataFrame(rows).sort_values(["kind", "rate"], ascending=[False, False])
    st.dataframe(
        segments,
        hide_index=True,
        column_config={
            "segment": st.column_config.TextColumn("Segment", pinned=True),
            "kind": st.column_config.TextColumn("Type", width="small"),
            "users": st.column_config.NumberColumn("Users", format="compact"),
            "rate": st.column_config.ProgressColumn(
                "From previous step" if index > 0 else "Share of signups",
                format="percent",
                step=0.001,
                min_value=0,
                max_value=1,
            ),
        },
        alt=f"Conversion into {step} by platform and country",
    )


# =============================================================================
# Feature dialog
# =============================================================================


@st.dialog("Feature details", width="large", icon=":material/widgets:")
def feature_dialog(feature: str, filters: data.Filters) -> None:
    usage = data.load_feature_usage()
    summary = data.feature_summary(usage, filters).set_index("feature")
    info = summary.loc[feature].to_dict()
    status = str(info["status"])
    status_color = {"GA": "green", "Beta": "orange", "New": "violet"}[status]
    tags = " ".join(f":gray-badge[{tag}]" for tag in info["tags"])
    st.markdown(f"**{feature}** :{status_color}-badge[{status}] {tags}")
    st.caption(f"Launched {info['launched']:%b %-d, %Y} · {filters.describe()}")

    change = info["change"]
    with st.grid(4, gap="small"):
        st.metric("Adoption", f"{info['adoption']:.0%}", border=True, height="stretch")
        st.metric(
            "Weekly users",
            charts.compact(float(info["users"])),
            f"{change:+.0%}" if pd.notna(change) else None,
            delta_description="vs. 8 weeks ago" if pd.notna(change) else None,
            border=True,
            height="stretch",
        )
        st.metric("Uses per user", f"{info['engagement']:.1f}", border=True, height="stretch")
        st.metric("Launched", f"{info['launched']:%b %Y}", border=True, height="stretch")

    weekly = data.feature_detail(usage, filters, feature)
    by_plan = data.feature_by_plan(usage, filters, feature)
    left, right = st.columns([3, 2])
    with left.card("Weekly users", caption="By platform, last 8 weeks", border=False):
        st.echarts_chart(
            charts.feature_weekly(weekly, theme()),
            height=240,
            alt=f"{feature} weekly users by platform over 8 weeks",
        )
    with right.card("Adoption by plan", caption="Share of weekly active users", border=False):
        st.echarts_chart(
            charts.feature_by_plan(by_plan),
            height=240,
            alt=f"{feature} adoption is highest on the {by_plan.loc[by_plan['adoption'].idxmax(), 'plan']} plan",
        )
