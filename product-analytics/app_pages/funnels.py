"""Funnels: a clickable activation funnel, per-platform small multiples, and
time to convert.

Clicking a funnel step, or a step's button in the table, opens a side drawer
with drop-off reasons and a segment comparison.
"""

import streamlit as st

import charts
import data
from components import card_menu, step_drawer, theme

FUNNEL_HEIGHT = 360
SMALL_HEIGHT = 150
CHART_HEIGHT = 290

filters = data.current_filters()

if filters.plans:
    st.caption(
        ":material/info: The plan filter doesn't apply to funnels: every user signs up on Free."
    )


def open_clicked_step() -> None:
    event = st.session_state.funnel_chart
    picked = [i for group in event.selection.selected for i in group["data_indices"]]
    # The callback also runs when a click clears the selection.
    if picked:
        step_drawer(picked[0], filters)


def open_step_from_table() -> None:
    step_drawer(st.session_state.step_click.row, filters)


funnel_col, table_col = st.columns([3, 2])
with funnel_col.card(
    "Activation funnel :green-badge[:material/verified:]",
    icon=":material/filter_alt:",
    caption="Users who signed up in the range and reached each step. Click a step for details.",
) as card:
    card_menu(card.header_extras, "funnel")
    with st.skeleton(height=FUNNEL_HEIGHT):
        funnel = data.load_funnel()
        totals = data.funnel_totals(funnel, filters)
        st.echarts_chart(
            charts.funnel(totals),
            on_select=open_clicked_step,
            key="funnel_chart",
            height=FUNNEL_HEIGHT,
            alt=f"{totals['from_top'].iloc[-1]:.1%} of signups upgraded to paid",
        )

with table_col.card(
    "Step conversion",
    icon=":material/table_rows:",
    caption="Share of signups reaching each step; changes vs. the prior period",
):
    # Position of the step with the lowest conversion from the previous one.
    rates = totals["from_previous"].tolist()
    biggest = min(range(1, len(rates)), key=lambda i: rates[i])
    table = totals.assign(details=":material/open_in_new: Details")
    st.dataframe(
        table,
        hide_index=True,
        placeholder="—",
        column_config={
            "step": st.column_config.TextColumn("Step"),
            "users": st.column_config.NumberColumn("Users", format="compact", width=64),
            # The funnel labels already show the step-to-step rate.
            "from_previous": None,
            "from_top": st.column_config.ProgressColumn(
                "From signup", format="percent", step=0.001, min_value=0, max_value=1, width=150
            ),
            "details": st.column_config.ButtonColumn(
                "Drill down",
                type="tertiary",
                key="step_click",
                on_click=open_step_from_table,
                width=96,
            ),
        },
        alt="Users and conversion rates for each activation funnel step",
    )
    st.caption(
        f":material/trending_down: Biggest drop: **{totals['step'].iloc[biggest]}** "
        f"({1 - float(totals['from_previous'].iloc[biggest]):.0%} of users stop before it)"
    )
    previous = data.previous_period(filters)
    before = data.funnel_totals(funnel, previous) if previous else None
    with st.grid(3, gap="small", min_column_width=120):
        for label, step in (
            ("Activation", "Created a doc"),
            ("Invites", "Invited a teammate"),
            ("Paid", "Upgraded to paid"),
        ):
            index = data.FUNNEL_STEPS.index(step)
            now = float(totals["from_top"].iloc[index])
            then = float(before["from_top"].iloc[index]) if before is not None else None
            st.metric(
                label,
                f"{now:.1%}",
                f"{(now - then) * 100:+.1f} pts" if then else None,
                help=f"Share of signups who reached “{step}”",
                border=True,
            )

st.subheader("By platform", anchor=False)
by_platform = data.funnel_by(funnel, filters, "platform")
paid_rate = by_platform[data.FUNNEL_STEPS[-1]] / by_platform[data.FUNNEL_STEPS[0]]
overall = totals["from_top"].iloc[-1]
with st.grid(3, gap="medium", min_column_width=260):
    for platform in filters.platforms:
        steps = by_platform.T[platform]
        rate = paid_rate[platform]
        with st.card(
            platform,
            icon={
                "Web": ":material/language:",
                "iOS": ":material/phone_iphone:",
                "Android": ":material/android:",
            }[platform],
            caption=f"{charts.compact(float(steps.iloc[0]))} signups",
        ) as card:
            if len(filters.platforms) > 1 and rate == paid_rate.max():
                card.header_extras.badge("Best", icon=":material/emoji_events:", color="green")
            st.metric(
                "Signup to paid",
                f"{rate:.1%}",
                f"{(rate - overall) * 100:+.1f} pts" if len(filters.platforms) > 1 else None,
                delta_description="vs. all platforms" if len(filters.platforms) > 1 else None,
                label_visibility="collapsed",
            )
            st.echarts_chart(
                charts.platform_steps(steps),
                height=SMALL_HEIGHT,
                alt=f"{platform}: {rate:.1%} of signups upgrade to paid",
            )

ttc_col, trend_col = st.columns(2)
with (
    ttc_col.card(
        "Time to convert",
        icon=":material/hourglass_top:",
        caption="Days from signup to upgrade, for users who upgraded",
    ),
    st.skeleton(height=CHART_HEIGHT),
):
    ttc = data.segment(data.load_time_to_convert(), filters, plans=False)
    wide = ttc.pivot_table(index="day", columns="platform", values="conversions", aggfunc="sum")
    wide = wide.reindex(columns=[p for p in data.PLATFORMS if p in wide.columns]).reset_index()
    cumulative = wide.drop(columns="day").sum(axis=1).cumsum()
    median_day = int((cumulative >= cumulative.iloc[-1] / 2).idxmax())
    st.echarts_chart(
        charts.time_to_convert(wide, median_day, theme()),
        height=CHART_HEIGHT,
        alt=f"Half of upgrades happen within {median_day} days of signup, most inside the trial",
    )
with trend_col.card(
    "Signup-to-paid by week",
    icon=":material/show_chart:",
    caption="Conversion of each weekly signup cohort",
):
    weekly = data.weekly_conversion(funnel, filters)
    st.echarts_chart(
        charts.weekly_conversion(weekly, theme()),
        height=CHART_HEIGHT,
        alt="Weekly signup-to-paid conversion is highest on web",
    )
