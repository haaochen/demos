"""Lumen product analytics: a multipage app with a shared, URL-bound toolbar.

Demonstrates:
- ``st.navigation(position="top")`` with per-page titles and icons, and a page
  header plus filter toolbar drawn once in the entrypoint before ``page.run()``
- Toolbar filters bound to the URL (``bind="query-params"``): a date range with
  custom quick-select presets, a platform segmented control, and a "Segment"
  popover with plan pills and a country multiselect
- Overview: certified KPIs with sparklines, an ECharts brush that drives a
  breakdown card, and a north-star card, loaded in parallel fragments
- Funnels: a clickable funnel that opens a side drawer, per-platform small
  multiples, and time-to-convert
- Retention: a cohort triangle heatmap whose click highlights a cohort curve
- Features: an adoption vs. engagement bubble map with quadrants and a feature
  table with progress, sparkline, badge, and button columns

All data is synthetic (``data.py``).
"""

from pathlib import Path

import streamlit as st

import data

ASSETS = Path(__file__).parent / "assets"

st.set_page_config(page_icon=ASSETS / "mark.svg", layout="wide")
st.logo(
    ASSETS / ("logo-dark.svg" if st.context.theme.type == "dark" else "logo-light.svg"),
    size="large",
)

page = st.navigation(
    [
        st.Page(
            "app_pages/overview.py",
            title="Overview",
            icon=":material/space_dashboard:",
            default=True,
        ),
        st.Page("app_pages/funnels.py", title="Funnels", icon=":material/filter_alt:"),
        st.Page("app_pages/retention.py", title="Retention", icon=":material/event_repeat:"),
        st.Page("app_pages/features.py", title="Features", icon=":material/widgets:"),
    ],
    position="top",
)

# Plain labels: a bound widget writes its displayed option label into the URL,
# so icon labels would turn `?platform=iOS` into `?platform=:material/...: iOS`.
PLATFORMS = ["All", *data.PLATFORMS]


def reset_filters() -> None:
    # Assign the keys instead of deleting them: a bound widget would read its old
    # value back from the URL.
    st.session_state.range = data.DEFAULT_RANGE
    st.session_state.platform = "All"
    st.session_state.plans = []
    st.session_state.countries = []


# Page header, shared by every page. `summary` is filled once the toolbar has
# set the filters.
with st.container(horizontal=True, vertical_alignment="center"):
    with st.container(gap=None):
        st.title(page.title, icon=page.icon, anchor=False)
        summary = st.empty()
    st.button("Reset", icon=":material/restart_alt:", type="tertiary", on_click=reset_filters)

with st.container(horizontal=True, vertical_alignment="center", gap="small"):
    st.date_input(
        "Date range",
        value=data.DEFAULT_RANGE,
        min_value=data.START,
        max_value=data.END,
        key="range",
        bind="query-params",
        format="MM/DD/YYYY",
        quick_select_options=data.quick_ranges(),
        label_visibility="collapsed",
        width=250,
    )
    st.segmented_control(
        "Platform",
        PLATFORMS,
        default="All",
        required=True,
        key="platform",
        bind="query-params",
        label_visibility="collapsed",
        size="large",
    )
    with st.popover("Segment", icon=":material/tune:"):
        st.pills(
            "Plans",
            data.PLANS,
            selection_mode="multi",
            key="plans",
            bind="query-params",
            help="Leave empty to include every plan.",
        )
        st.multiselect(
            "Countries",
            data.COUNTRIES,
            key="countries",
            bind="query-params",
            placeholder="All countries",
        )

filters = data.current_filters()
summary.caption(f":material/filter_list: {filters.describe()}")

page.run()
