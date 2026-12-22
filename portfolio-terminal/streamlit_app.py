"""Meridian: a portfolio and markets terminal for a multi-asset fund.

Demonstrates:
- A dense bento terminal built with ``st.grid`` (pixel ``row_height``,
  ``column_span`` / ``row_span``) and ``st.card`` panels
- A command bar: ticker search bound to the URL, timeframe buttons with
  keyboard shortcuts, and a ⋮ menu with a shortcut reference and a reset
- Layout-first loading: every card frame and skeleton paints before the one
  cached market-data load, then each skeleton fills in place
- ``st.echarts_chart`` candlesticks over a volume panel (two grids, one zoom),
  a selectable holdings treemap that drives the chart, fund vs. benchmark over
  its drawdown, a correlation heatmap, and diverging active-weight bars
- Risk tiles (``st.metric`` with sparklines) and a positions table with
  sparklines, P&L coloring, and a ``ButtonColumn`` that opens drawers
- An order ticket drawer with a validated ``st.form`` that stages orders in a
  session blotter

All data is synthetic. Replace ``data.load_market`` with your feeds.
"""

from __future__ import annotations

from typing import Literal

import streamlit as st

import charts
import components
import data

st.set_page_config(
    page_title="Meridian terminal",
    page_icon=":material/candlestick_chart:",
    layout="wide",
)

ROW_HEIGHT = 148
WATCH_HEIGHT = 160
TABLE_ROW_HEIGHT = 30
# Header plus one row per holding, and the grid's border.
POSITIONS_HEIGHT = TABLE_ROW_HEIGHT * (len(data.SECURITIES) + 1) + 2
# "normal" deltas use the theme's green and red, set to blue and orange.
MetricColor = Literal["normal", "yellow"]
components.init_state()
if pending := st.session_state.pop("pending_order", None):
    components.order_drawer(pending)

# =============================================================================
# Command bar
# =============================================================================

with st.container(horizontal=True, vertical_alignment="center", gap="small"):
    with st.container(gap=None, width="content"):
        st.title("Meridian", icon=":material/candlestick_chart:", anchor=False)
        # A skeleton, not st.empty(): it keeps the previous caption mounted while
        # a rerun loads the data, so the page below doesn't jump up by a line.
        header_caption = st.skeleton(height=18)
    st.space("stretch")
    ticker = st.selectbox(
        "Ticker",
        list(data.SECURITIES),
        format_func=lambda t: f"{t} · {data.SECURITIES[t][0]}",
        key="ticker",
        bind="query-params",
        icon=":material/search:",
        label_visibility="collapsed",
        placeholder="Search holdings",
        width=300,
    )
    with st.container(horizontal=True, gap="xxsmall", width="content"):
        for timeframe, shortcut in components.SHORTCUTS.items():
            st.button(
                timeframe,
                key=f"tf_{timeframe}",
                shortcut=shortcut,
                type="primary"
                if st.session_state.timeframe == timeframe
                else "secondary",
                on_click=components.set_timeframe,
                args=(timeframe,),
                size="small",
            )
    st.menu_button(
        ":material/more_vert:",
        list(components.MENU),
        type="tertiary",
        help="More options",
        key="terminal_menu",
        on_click=components.handle_menu,
    )

timeframe = st.session_state.timeframe

# Watchlist strip: one skeleton per tile until the market data arrives. The grid
# fills the width on desktop and keeps its columns (scrolling) on a phone.
with st.grid(len(data.WATCHLIST), min_column_width=130, wrap=False, gap="xsmall"):
    watch_slots = [st.skeleton(height=WATCH_HEIGHT) for _ in data.WATCHLIST]

# =============================================================================
# Bento grid: frames and skeletons first
# =============================================================================

RISK_TILES = [
    ("nav", "NAV", ":material/account_balance:"),
    ("var95", "VaR 95% (1D)", ":material/shield:"),
    ("beta", "Beta vs. benchmark", ":material/compare_arrows:"),
    ("sharpe", "Sharpe ratio", ":material/insights:"),
    ("drawdown", "Max drawdown", ":material/south_east:"),
    ("volatility", "Volatility", ":material/ssid_chart:"),
]

# dense backfills the holes the spanning cards leave below six columns. The
# panels are independent, so their visual order may differ from the source.
grid = st.grid(6, row_height=ROW_HEIGHT, gap="xsmall", min_column_width=180, dense=True)
risk_slots = {key: grid.skeleton(height="stretch") for key, _, _ in RISK_TILES}

with grid.cell(column_span=4, row_span=3):
    with st.card(
        f"{ticker} · {data.SECURITIES[ticker][0]}",
        icon=":material/candlestick_chart:",
        caption=f"Daily candles, {timeframe} · 20/50-day averages · volume",
    ) as candle_card:
        candle_slot = st.skeleton(height="stretch")

with grid.cell(column_span=2, row_span=3):
    with st.card(
        "Selected holding", icon=":material/info:", caption="Click a treemap tile"
    ) as detail_card:
        detail_card.header_extras.button(
            "Trade",
            icon=":material/swap_horiz:",
            shortcut=components.TRADE_SHORTCUT,
            on_click=components.order_drawer,
            args=(ticker,),
            key="trade_selected",
        )
        detail_slot = st.skeleton(height="stretch")

with grid.cell(column_span=3, row_span=3):
    with st.card(
        "Holdings",
        icon=":material/grid_view:",
        caption="Size: weight · color: today's move · click to select",
    ):
        treemap_slot = st.skeleton(height="stretch")

with grid.cell(column_span=3, row_span=3):
    with st.card(
        "Fund vs. benchmark",
        icon=":material/show_chart:",
        caption=f"Indexed to 100 at the start of {timeframe} · drawdown from peak",
    ):
        performance_slot = st.skeleton(height="stretch")

with grid.cell(column_span=2, row_span=3):
    with st.card(
        "Correlation", icon=":material/blur_on:", caption="Top 10 holdings, 90 days"
    ):
        correlation_slot = st.skeleton(height="stretch")

with grid.cell(column_span=2, row_span=3):
    with st.card(
        "Active weight",
        icon=":material/balance:",
        caption=f"Fund minus {data.BENCHMARK}, in points",
    ):
        active_slot = st.skeleton(height="stretch")

with grid.cell(column_span=2, row_span=3):
    with st.card(
        "Order blotter", icon=":material/receipt_long:", caption="Staged this session"
    ) as blotter_card:
        orders = components.blotter_frame()
        blotter_card.header_extras.badge(
            f"{len(orders)} staged", color="primary" if len(orders) else "gray"
        )
        if orders.empty:
            with st.container(
                height="stretch",
                horizontal_alignment="center",
                vertical_alignment="center",
            ):
                st.markdown("**No staged orders**", text_alignment="center")
                st.caption(
                    f"No orders yet. Press `{components.TRADE_SHORTCUT}` to trade the "
                    "selected holding, or pick Trade in a position's action menu.",
                    text_alignment="center",
                )
        else:
            st.dataframe(
                orders,
                hide_index=True,
                # Hug the rows, up to the card body's height.
                height=min(TABLE_ROW_HEIGHT * (len(orders) + 1) + 2, 362),
                row_height=TABLE_ROW_HEIGHT,
                column_config={
                    "time": st.column_config.TextColumn("Time", width=64),
                    "ticker": st.column_config.TextColumn("Ticker", width=52),
                    "side": st.column_config.TextColumn("Side", width=44),
                    "quantity": st.column_config.NumberColumn(
                        "Qty", format="%,d", width=60
                    ),
                    "type": None,
                    "limit": st.column_config.NumberColumn(
                        "Limit", format="%.2f", width=60
                    ),
                    "tif": None,
                    "notional": st.column_config.NumberColumn(
                        "Notional", format="compact", width=70
                    ),
                    "status": None,
                },
                placeholder="—",
                alt="Orders staged in this session",
            )

# Below the grid, so the table can show every row without a scrollbar.
with st.card(
    "Positions",
    icon=":material/table_rows:",
    caption="Sorted by market value · Trade or Details from each row's ⋮ menu",
):
    positions_slot = st.skeleton(height=POSITIONS_HEIGHT)

# =============================================================================
# One load, then every slot fills in place
# =============================================================================

market = data.load_market()
risk = data.risk(market, timeframe)
table = data.positions(market)
stats = data.security_stats(market, ticker)

header_caption.caption(
    f"{data.FUND_NAME} · NAV {charts.money(risk.nav)} · "
    f"as of {data.AS_OF:%b %d, %Y} close · {timeframe} view"
)

for slot, symbol in zip(watch_slots, data.WATCHLIST, strict=True):
    close = market.closes[symbol]
    change = (close.iloc[-1] / close.iloc[-2] - 1) * 100
    slot.metric(
        symbol,
        f"{close.iloc[-1]:,.2f}",
        f"{change:+.2f}%",
        chart_data=close.iloc[-30:].round(2),
        chart_type="area",
        border=True,
        width="stretch",
        help=data.SECURITIES[symbol][0],
    )


def trend_change(key: str, digits: int = 2, unit: str = "") -> str:
    """Change of a risk trend over its 60-day sparkline."""
    trend = risk.trends[key]
    return f"{trend[-1] - trend[0]:+.{digits}f}{unit}"


risk_values: dict[str, tuple[str, str, str | None, MetricColor]] = {
    "nav": (
        charts.money(risk.nav),
        f"{'+' if risk.day_pnl >= 0 else ''}{charts.money(risk.day_pnl)}",
        "today",
        "normal",
    ),
    "var95": (
        charts.money(risk.var95),
        f"{risk.var95 / risk.nav:.2%} of NAV",
        None,
        "yellow",
    ),
    "beta": (f"{risk.beta:.2f}", trend_change("beta"), "60 days", "yellow"),
    "sharpe": (f"{risk.sharpe:.2f}", trend_change("sharpe"), "60 days", "yellow"),
    "drawdown": (
        f"{risk.max_drawdown:.1f}%",
        f"{risk.trends['drawdown'][-1]:.1f}% now",
        None,
        "yellow",
    ),
    "volatility": (
        f"{risk.volatility:.1f}%",
        trend_change("volatility", 1, " pts"),
        "60 days",
        "yellow",
    ),
}
for key, label, icon in RISK_TILES:
    value, delta, description, color = risk_values[key]
    risk_slots[key].metric(
        label,
        value,
        delta,
        delta_color=color,
        delta_arrow="auto" if key in ("nav", "beta", "sharpe", "volatility") else "off",
        delta_description=description,
        chart_data=risk.trends[key],
        chart_type="area" if key in ("nav", "drawdown") else "line",
        icon=icon,
        border=True,
        height="stretch",
        help=f"Over the {timeframe} window. The sparkline shows the last 60 trading days.",
    )

candle_slot.echarts_chart(
    charts.candlestick(data.candles(market, ticker, timeframe), ticker),
    height="stretch",
    key="candles",
    alt=f"{ticker} daily candles over {timeframe}, last close {stats['price']:,.2f}",
)

position_in_range = (stats["price"] - stats["low_52w"]) / (
    stats["high_52w"] - stats["low_52w"]
)
with detail_slot.container(gap="small"):
    with st.container(horizontal=True, gap="small"):
        components.last_price_metric(stats)
        components.pnl_metric(stats)
    st.progress(
        min(max(position_in_range, 0.0), 1.0),
        text=(
            f"52-week range {stats['low_52w']:,.2f} – {stats['high_52w']:,.2f} · "
            f"at {position_in_range:.0%}"
        ),
    )
    st.table(
        {
            "Sector": data.SECURITIES[ticker][1],
            "Weight": f"{stats['weight']:.2f}% of NAV",
            "Market value": charts.money(stats["market_value"]),
            "Shares": f"{stats['shares']:,.0f}",
            "Cost basis": f"{stats['cost_basis']:,.2f}",
            "Beta (1Y)": f"{stats['beta']:.2f}",
            "Volatility (3M)": f"{stats['vol']:.1f}%",
        },
        border="horizontal",
        alt=f"Key figures for the {ticker} position",
    )

treemap_option = charts.holdings_treemap(table, ticker)
treemap_labels = charts.treemap_node_names(treemap_option)
treemap_slot.echarts_chart(
    treemap_option,
    height="stretch",
    key="holdings_map",
    # st.echarts_chart has no args=, so a lambda passes the node names.
    on_select=lambda: components.select_from_treemap(treemap_labels),
    alt="Holdings by weight and sector, colored by today's price move",
)

performance_df = data.performance(market, timeframe)
fund_change = performance_df["Fund"].iloc[-1] - 100
bench_change = performance_df[data.BENCHMARK].iloc[-1] - 100
performance_slot.echarts_chart(
    charts.performance(performance_df),
    height="stretch",
    alt=(
        f"Over {timeframe} the fund returned {fund_change:+.1f}% vs. "
        f"{bench_change:+.1f}% for the benchmark; deepest drawdown "
        f"{performance_df['Drawdown'].min():.1f}%"
    ),
)
correlation_slot.echarts_chart(
    charts.correlation_heatmap(data.correlations(market)),
    height="stretch",
    alt="Equities move together, while the bond funds and gold diversify",
)
active = data.sector_active(market)
top_over = active.iloc[-1]
top_under = active.iloc[0]
active_slot.echarts_chart(
    charts.sector_active(active),
    height="stretch",
    alt=(
        f"Most overweight {top_over['sector']} ({top_over['active']:+.1f} points), "
        f"most underweight {top_under['sector']} ({top_under['active']:+.1f} points)"
    ),
)

styled = table.style.map(
    lambda v: (
        f"color: {charts.UP}" if v > 0 else f"color: {charts.DOWN}" if v < 0 else ""
    ),
    subset=["day_pct", "pnl", "pnl_pct"],
)
positions_slot.dataframe(
    styled,
    hide_index=True,
    height=POSITIONS_HEIGHT,
    row_height=TABLE_ROW_HEIGHT,
    key="positions",
    column_config={
        "ticker": st.column_config.TextColumn("Ticker", pinned=True, width="small"),
        "name": st.column_config.TextColumn("Name", width="medium"),
        "sector": "Sector",
        "shares": st.column_config.NumberColumn("Shares", format="%,d"),
        "price": st.column_config.NumberColumn("Last", format="%,.2f"),
        "day_pct": st.column_config.NumberColumn("Day", format="%+.2f%%"),
        "market_value": st.column_config.NumberColumn("Market value", format="compact"),
        "weight": st.column_config.ProgressColumn(
            "Weight", format="percent", min_value=0, max_value=0.1
        ),
        "pnl": st.column_config.NumberColumn("Unrealized P&L", format="compact"),
        "pnl_pct": st.column_config.NumberColumn("P&L %", format="%+.1f%%"),
        "trend": st.column_config.LineChartColumn("30 days"),
        "action": st.column_config.ButtonColumn(
            "Action",
            key="positions_click",
            on_click=components.handle_position_click,
            args=(table,),
            type="tertiary",
        ),
    },
    alt="Fund positions with price, daily move, weight, and unrealized P&L",
)
