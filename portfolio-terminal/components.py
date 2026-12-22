"""Drawers, the order blotter, and the keyboard shortcut reference."""

from __future__ import annotations

from datetime import datetime

import pandas as pd
import streamlit as st

import charts
import data

# Timeframe -> keyboard shortcut. "C" and "R" are reserved by Streamlit.
SHORTCUTS = {
    "1M": "1",
    "3M": "3",
    "6M": "6",
    "YTD": "Y",
    "1Y": "Shift+Y",
    "2Y": "2",
}
TRADE_SHORTCUT = "T"
DEFAULT_TICKER = "QTX"
MAX_DEVIATION = 0.10  # Limit prices must stay within 10% of the last price.


def init_state() -> None:
    st.session_state.setdefault("blotter", [])
    if "timeframe" not in st.session_state:
        # Buttons can't bind to the URL, so the timeframe syncs by hand.
        url_value = st.query_params.get("tf", data.DEFAULT_TIMEFRAME)
        st.session_state.timeframe = (
            url_value if url_value in data.TIMEFRAMES else data.DEFAULT_TIMEFRAME
        )


MENU = {
    ":material/keyboard: Keyboard shortcuts": "shortcuts",
    ":material/restart_alt: Reset view": "reset",
}


def handle_menu() -> None:
    # A callback runs before the widgets, so it may reset the bound ticker.
    action = MENU.get(st.session_state.terminal_menu)
    if action == "shortcuts":
        shortcuts_dialog()
    elif action == "reset":
        set_timeframe(data.DEFAULT_TIMEFRAME)
        st.session_state.ticker = DEFAULT_TICKER


def set_timeframe(timeframe: str) -> None:
    st.session_state.timeframe = timeframe
    st.query_params["tf"] = timeframe


def select_from_treemap(labels: list[str]) -> None:
    """Select the clicked holding. ``labels`` lists the treemap's nodes in order."""
    event = st.session_state.holdings_map
    for group in event.selection.selected:
        for index in group["data_indices"]:
            if 0 <= index < len(labels) and labels[index] in data.SECURITIES:
                st.session_state.ticker = labels[index]
                return


def last_price_metric(stats: dict[str, float]) -> None:
    st.metric(
        "Last",
        f"{stats['price']:,.2f}",
        f"{stats['day_pct']:+.2f}%",
        delta_description="today",
    )


def pnl_metric(stats: dict[str, float]) -> None:
    pnl_pct = (stats["price"] / stats["cost_basis"] - 1) * 100
    st.metric(
        "Unrealized P&L",
        charts.money(stats["pnl"]),
        f"{pnl_pct:+.1f}%",
        delta_description="vs. cost",
    )


@st.dialog("Order ticket", position="right", width=440, icon=":material/swap_horiz:")
def order_drawer(ticker: str) -> None:
    market = data.load_market()
    stats = data.security_stats(market, ticker)
    name = data.SECURITIES[ticker][0]
    st.markdown(f"**{ticker}** · {name}")
    with st.container(horizontal=True):
        last_price_metric(stats)
        st.metric(
            "Position",
            f"{stats['shares']:,.0f} sh",
            f"{stats['weight']:.2f}% of NAV",
            delta_color="gray",
            delta_arrow="off",
            delta_description=charts.money(stats["market_value"]),
        )
    side = st.segmented_control(
        "Side", ["Buy", "Sell"], default="Buy", required=True, key="order_side"
    )
    order_type = st.segmented_control(
        "Order type",
        ["Market", "Limit"],
        default="Market",
        required=True,
        key="order_type",
    )
    with st.form("order_form", border=False):
        quantity = st.number_input(
            "Quantity (shares)", min_value=1, step=100, value=1000, key="order_qty"
        )
        limit = None
        if order_type == "Limit":
            limit = st.number_input(
                "Limit price",
                min_value=0.01,
                value=round(stats["price"], 2),
                step=0.05,
                format="%.2f",
                key="order_limit",
            )
        tif = st.segmented_control(
            "Time in force", ["Day", "GTC", "IOC"], default="Day", required=True
        )
        note = st.text_input(
            "Note", placeholder="Rationale for the record", max_chars=120
        )
        submitted = st.form_submit_button(
            f"Stage {side.lower()} order",
            type="primary",
            icon=":material/send:",
            width="stretch",
            key="order_submit",
        )
    if not submitted:
        st.caption(
            f"Orders are staged in this session's blotter. Limit prices must be "
            f"within {MAX_DEVIATION:.0%} of the last price."
        )
        return
    errors = []
    if side == "Sell" and quantity > stats["shares"]:
        errors.append(
            f"You hold {stats['shares']:,.0f} shares, so you can't sell {quantity:,}."
        )
    if limit is not None and abs(limit / stats["price"] - 1) > MAX_DEVIATION:
        errors.append(
            f"The limit {limit:,.2f} is more than {MAX_DEVIATION:.0%} away from "
            f"the last price {stats['price']:,.2f}."
        )
    if errors:
        for error in errors:
            st.error(error, icon=":material/error:")
        return
    price = limit if limit is not None else stats["price"]
    st.session_state.blotter.append(
        {
            "time": datetime.now().strftime("%H:%M:%S"),
            "ticker": ticker,
            "side": side,
            "quantity": int(quantity),
            "type": order_type,
            "limit": limit,
            "tif": tif,
            "notional": price * quantity,
            "status": "Staged",
            "note": note,
        }
    )
    st.toast(
        f"{side} {quantity:,} {ticker} staged · {charts.money(price * quantity)}",
        icon=":material/check_circle:",
    )
    st.rerun()


@st.dialog("Position details", position="right", width=480, icon=":material/info:")
def details_drawer(ticker: str) -> None:
    market = data.load_market()
    stats = data.security_stats(market, ticker)
    name, sector, asset_class, *_ = data.SECURITIES[ticker]
    st.markdown(f"**{ticker}** · {name}")
    with st.container(horizontal=True):
        last_price_metric(stats)
        pnl_metric(stats)
    st.echarts_chart(
        charts.price_line(market.closes[ticker]),
        height=200,
        alt=f"{ticker} closing prices over the last 90 days",
    )
    st.table(
        {
            "Sector": sector,
            "Asset class": asset_class,
            "Shares": f"{stats['shares']:,.0f}",
            "Market value": charts.money(stats["market_value"]),
            "Weight": f"{stats['weight']:.2f}%",
            "Cost basis": f"{stats['cost_basis']:,.2f}",
            "52-week range": f"{stats['low_52w']:,.2f} – {stats['high_52w']:,.2f}",
            "Beta (1Y)": f"{stats['beta']:.2f}",
            "Volatility (3M)": f"{stats['vol']:.1f}%",
        },
        border="horizontal",
        alt=f"Key figures for the {ticker} position",
    )
    if st.button(
        "Trade", icon=":material/swap_horiz:", type="primary", width="stretch"
    ):
        # One dialog per run: close this drawer with a full rerun, and the page
        # opens the order ticket on that run.
        st.session_state.pending_order = ticker
        st.rerun()


def handle_position_click(table: pd.DataFrame) -> None:
    click = st.session_state.positions_click
    ticker = str(table.iloc[click.row]["ticker"])
    if "Trade" in click.label:
        order_drawer(ticker)
    else:
        details_drawer(ticker)


@st.dialog("Keyboard shortcuts", icon=":material/keyboard:")
def shortcuts_dialog() -> None:
    st.table(
        {
            **{f"Timeframe {tf}": f"`{key}`" for tf, key in SHORTCUTS.items()},
            "Trade the selected ticker": f"`{TRADE_SHORTCUT}`",
            "Rerun": "`R`",
        },
        border="horizontal",
        alt="Keyboard shortcuts",
    )
    st.caption(
        "Shortcuts work while focus isn't in a text field. Search has no shortcut "
        "yet; click it or tab to it."
    )


def blotter_frame() -> pd.DataFrame:
    rows = st.session_state.blotter
    columns = [
        "time",
        "ticker",
        "side",
        "quantity",
        "type",
        "limit",
        "tif",
        "notional",
        "status",
    ]
    if not rows:
        return pd.DataFrame(
            {
                "time": pd.Series(dtype="string"),
                "ticker": pd.Series(dtype="string"),
                "side": pd.Series(dtype="string"),
                "quantity": pd.Series(dtype="int"),
                "type": pd.Series(dtype="string"),
                "limit": pd.Series(dtype="float"),
                "tif": pd.Series(dtype="string"),
                "notional": pd.Series(dtype="float"),
                "status": pd.Series(dtype="string"),
            }
        )
    return pd.DataFrame(rows)[columns].iloc[::-1].reset_index(drop=True)
