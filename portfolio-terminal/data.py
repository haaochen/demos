"""Mock market data for the Meridian terminal.

Prices are a seeded factor model: every security follows the market, its
sector, and its own noise, so correlations, betas, and drawdowns look real.
Replace ``load_market`` with your market data and position feeds.
"""

from __future__ import annotations

import time
from dataclasses import dataclass
from datetime import date

import numpy as np
import pandas as pd
import streamlit as st

# Loaders sleep this long so the layout-first loading shows. Set it to 0 when
# you replace the generator with real feeds.
SIMULATED_LATENCY_S = 1.2

AS_OF = date(2026, 12, 18)
TRADING_DAYS = 504
CASH = 61_400_000.0
FUND_NAME = "Meridian Global Multi-Asset"
BENCHMARK = "MGX global 70/30"

TIMEFRAMES: dict[str, int | None] = {
    "1M": 21,
    "3M": 63,
    "6M": 126,
    "YTD": None,
    "1Y": 252,
    "2Y": TRADING_DAYS,
}
DEFAULT_TIMEFRAME = "6M"

# ticker: (name, sector, asset class, target weight, beta, daily vol, start price)
SECURITIES: dict[str, tuple[str, str, str, float, float, float, float]] = {
    "QTX": ("Quantix Systems", "Technology", "Equity", 0.074, 1.25, 0.017, 182),
    "LMNS": ("Lumen Semiconductor", "Technology", "Equity", 0.061, 1.45, 0.022, 96),
    "HLXC": ("Helix Cloud", "Technology", "Equity", 0.052, 1.30, 0.020, 241),
    "ORBT": ("Orbital Networks", "Communication", "Equity", 0.038, 1.05, 0.016, 64),
    "PIXL": ("Pixelhaus Media", "Communication", "Equity", 0.024, 1.15, 0.019, 38),
    "CRDN": ("Cardinal Health Labs", "Healthcare", "Equity", 0.047, 0.70, 0.012, 133),
    "GNMX": ("Genomix Therapeutics", "Healthcare", "Equity", 0.029, 1.10, 0.024, 57),
    "VTLS": ("Vitalis Devices", "Healthcare", "Equity", 0.026, 0.80, 0.013, 88),
    "NRTH": ("Northgate Bancorp", "Financials", "Equity", 0.044, 1.05, 0.014, 71),
    "KSTL": ("Keystone Insurance", "Financials", "Equity", 0.031, 0.85, 0.011, 154),
    "ARCP": ("Arcadia Payments", "Financials", "Equity", 0.036, 1.20, 0.018, 209),
    "SOLR": ("Solaris Renewables", "Energy", "Equity", 0.027, 1.10, 0.021, 42),
    "BRNT": ("Brentwood Oil & Gas", "Energy", "Equity", 0.022, 0.95, 0.017, 77),
    "FORG": ("Forge Industrial", "Industrials", "Equity", 0.039, 1.00, 0.014, 118),
    "AERO": ("Aerodyne Systems", "Industrials", "Equity", 0.028, 1.05, 0.016, 164),
    "RAIL": ("Transcon Rail", "Industrials", "Equity", 0.019, 0.85, 0.012, 92),
    "MRKT": ("Marketplace Holdings", "Consumer", "Equity", 0.041, 1.20, 0.018, 146),
    "BREW": ("Copperline Beverages", "Consumer", "Equity", 0.023, 0.60, 0.010, 59),
    "HOME": ("Hearthstone Living", "Consumer", "Equity", 0.018, 0.90, 0.015, 47),
    "GRID": ("Gridline Utilities", "Utilities", "Equity", 0.021, 0.45, 0.009, 66),
    "MTLX": ("Metallix Mining", "Materials", "Equity", 0.017, 1.15, 0.020, 34),
    "TBND": (
        "Treasury 7-10Y fund",
        "Fixed income",
        "Bond fund",
        0.078,
        -0.20,
        0.004,
        101,
    ),
    "CRPB": (
        "Investment grade credit",
        "Fixed income",
        "Bond fund",
        0.052,
        0.15,
        0.004,
        98,
    ),
    "GLDX": ("Gold bullion trust", "Commodities", "Commodity", 0.036, 0.05, 0.009, 187),
    "ENRX": (
        "Broad energy futures",
        "Commodities",
        "Commodity",
        0.012,
        0.40,
        0.015,
        24,
    ),
}

# Sector weights of the benchmark, in percent of NAV.
BENCHMARK_WEIGHTS = {
    "Technology": 17.0,
    "Communication": 6.0,
    "Healthcare": 9.0,
    "Financials": 11.0,
    "Energy": 4.0,
    "Industrials": 8.0,
    "Consumer": 9.0,
    "Utilities": 2.5,
    "Materials": 3.5,
    "Fixed income": 27.0,
    "Commodities": 3.0,
}
SECTORS = list(BENCHMARK_WEIGHTS)

WATCHLIST = ["QTX", "LMNS", "ARCP", "SOLR", "GNMX", "TBND", "GLDX", "ENRX"]


@dataclass(frozen=True)
class Market:
    """Everything the terminal reads, as one cached load."""

    prices: pd.DataFrame  # Long: date, ticker, open, high, low, close, volume
    closes: pd.DataFrame  # Wide: date index, one column per ticker
    benchmark: pd.Series  # Benchmark level by date
    holdings: pd.DataFrame  # One row per ticker: static info, shares, cost


@st.cache_data(ttl="15m", show_spinner="Loading market data…")
def load_market() -> Market:
    """Two years of daily OHLCV for every holding, plus the benchmark."""
    time.sleep(SIMULATED_LATENCY_S)
    rng = np.random.default_rng(7)
    dates = pd.bdate_range(end=pd.Timestamp(AS_OF), periods=TRADING_DAYS)
    n = len(dates)

    def noise(scale: float | np.ndarray) -> np.ndarray:
        # Zero-mean noise, so the drifts below set each path's overall shape.
        draws = rng.normal(0, scale, n)
        return draws - draws.mean()

    # Market factor with a sell-off in the first year and a calmer recovery.
    mkt_drift = np.full(n, 0.0007)
    mkt_vol = np.full(n, 0.0085)
    mkt_drift[150:205] = -0.0032
    mkt_vol[150:230] = 0.0155
    mkt_drift[205:260] = 0.0024
    mkt = mkt_drift + noise(mkt_vol)
    sector_factor = {s: noise(0.006) for s in SECTORS}

    frames = []
    for i, (ticker, (_, sector, _, _, beta, vol, start)) in enumerate(
        SECURITIES.items()
    ):
        drift = rng.normal(0.0002, 0.0003)
        loading = 0.3 if sector == "Fixed income" else 0.8
        returns = (
            beta * mkt + loading * sector_factor[sector] + drift + noise(vol * 0.75)
        )
        close = start * np.cumprod(1 + returns)
        prev = np.concatenate([[start], close[:-1]])
        open_ = prev * (1 + rng.normal(0, vol * 0.3, n))
        wick = np.abs(rng.normal(0, vol * 0.55, (2, n)))
        high = np.maximum(open_, close) * (1 + wick[0])
        low = np.minimum(open_, close) * (1 - wick[1])
        base_volume = 1.8e6 * (1.6 if i < 5 else 1.0)
        volume = (
            base_volume * np.exp(rng.normal(0, 0.28, n)) * (1 + 9 * np.abs(returns))
        )
        frames.append(
            pd.DataFrame(
                {
                    "date": dates,
                    "ticker": ticker,
                    "open": open_,
                    "high": high,
                    "low": low,
                    "close": close,
                    "volume": volume.round(),
                }
            )
        )
    prices = pd.concat(frames, ignore_index=True)
    closes = prices.pivot(index="date", columns="ticker", values="close")[
        list(SECURITIES)
    ]

    bench_returns = 0.7 * mkt + 0.3 * rng.normal(0.00015, 0.003, n)
    benchmark = pd.Series(1000 * np.cumprod(1 + bench_returns), index=dates)

    nav_ex_cash = 2_410_000_000 - CASH
    last = closes.iloc[-1]
    total_weight = sum(spec[3] for spec in SECURITIES.values())
    holdings = pd.DataFrame(
        [
            {
                "ticker": t,
                "name": name,
                "sector": sector,
                "asset_class": asset_class,
                "beta_model": beta,
                "shares": round(weight / total_weight * nav_ex_cash / last[t], -2),
            }
            for t, (name, sector, asset_class, weight, beta, _, _) in SECURITIES.items()
        ]
    ).set_index("ticker")
    gain = rng.uniform(-0.18, 0.65, len(holdings))
    holdings["cost_basis"] = (last / (1 + gain)).round(2)
    return Market(prices, closes, benchmark, holdings)


def window_start(index: pd.Index, timeframe: str) -> pd.Timestamp:
    """First date of ``timeframe`` (a ``TIMEFRAMES`` key) within ``index``."""
    index = pd.DatetimeIndex(index)
    if timeframe == "YTD":
        return index[index >= pd.Timestamp(date(AS_OF.year, 1, 1))][0]
    days = TIMEFRAMES[timeframe] or len(index)
    return index[-min(days, len(index))]


def nav_series(market: Market) -> pd.Series:
    """Fund NAV by date: today's shares at each day's close, plus cash."""
    shares = market.holdings["shares"]
    return market.closes.mul(shares, axis=1).sum(axis=1) + CASH


def positions(market: Market) -> pd.DataFrame:
    """The positions table: one row per holding, sorted by market value."""
    closes = market.closes
    last, prev = closes.iloc[-1], closes.iloc[-2]
    h = market.holdings
    mv = h["shares"] * last
    nav = mv.sum() + CASH
    table = pd.DataFrame(
        {
            "ticker": h.index,
            "name": h["name"],
            "sector": h["sector"],
            "shares": h["shares"],
            "price": last,
            "day_pct": (last / prev - 1) * 100,
            "market_value": mv,
            "weight": mv / nav,
            "pnl": (last - h["cost_basis"]) * h["shares"],
            "pnl_pct": (last / h["cost_basis"] - 1) * 100,
            "trend": [closes[t].iloc[-30:].round(2).tolist() for t in h.index],
            "action": [[":material/swap_horiz: Trade", ":material/info: Details"]]
            * len(h),
        }
    )
    return table.sort_values("market_value", ascending=False).reset_index(drop=True)


def candles(market: Market, ticker: str, timeframe: str) -> pd.DataFrame:
    """OHLCV, moving averages, and up/down volume for one ticker's window."""
    df = market.prices[market.prices["ticker"] == ticker].set_index("date")
    df = df.assign(
        ma20=df["close"].rolling(20).mean(),
        ma50=df["close"].rolling(50).mean(),
    )
    df = df.loc[window_start(df.index, timeframe) :]
    up = df["close"] >= df["open"]
    return pd.DataFrame(
        {
            # A category axis skips weekends, so the dates are labels.
            "date": pd.DatetimeIndex(df.index).strftime("%m/%d/%y"),
            "open": df["open"].round(2),
            "close": df["close"].round(2),
            "low": df["low"].round(2),
            "high": df["high"].round(2),
            "MA 20": df["ma20"].round(2),
            "MA 50": df["ma50"].round(2),
            "Volume up": df["volume"].where(up),
            "Volume down": df["volume"].where(~up),
        }
    )


def performance(market: Market, timeframe: str) -> pd.DataFrame:
    """Fund and benchmark indexed to 100 at the window start, and the drawdown.

    The drawdown is in percent from the fund's running peak over all history.
    """
    nav = nav_series(market)
    start = window_start(nav.index, timeframe)
    drawdown = (nav / nav.cummax() - 1) * 100
    fund = nav.loc[start:]
    bench = market.benchmark.loc[start:]
    return pd.DataFrame(
        {
            "date": fund.index,
            "Fund": (fund / fund.iloc[0] * 100).round(2),
            BENCHMARK: (bench / bench.iloc[0] * 100).round(2),
            "Drawdown": drawdown.loc[start:].round(2),
        }
    )


@dataclass(frozen=True)
class Risk:
    nav: float
    day_pnl: float
    day_pct: float
    var95: float
    beta: float
    sharpe: float
    max_drawdown: float
    volatility: float
    trends: dict[str, list[float]]


def risk(market: Market, timeframe: str) -> Risk:
    """Risk statistics over the window, with 60-day rolling trends."""
    nav = nav_series(market)
    returns = nav.pct_change().dropna()
    bench = market.benchmark.pct_change().dropna()
    start = window_start(nav.index, timeframe)
    r, b = returns.loc[start:], bench.loc[start:]
    # Rolling windows need some history, so short timeframes still get one.
    roll = 21 if len(r) < 63 else 63

    def rolling_beta(x: pd.Series, y: pd.Series) -> pd.Series:
        return x.rolling(roll).cov(y) / y.rolling(roll).var()

    dd = nav / nav.cummax() - 1
    trend_from = returns.index[-60]
    trends = {
        "nav": nav.loc[trend_from:].tolist(),
        "var95": (-returns.rolling(roll).quantile(0.05) * nav)
        .loc[trend_from:]
        .tolist(),
        "beta": rolling_beta(returns, bench).loc[trend_from:].tolist(),
        "sharpe": (
            returns.rolling(roll).mean() / returns.rolling(roll).std() * np.sqrt(252)
        )
        .loc[trend_from:]
        .tolist(),
        "drawdown": (dd * 100).loc[trend_from:].tolist(),
        "volatility": (returns.rolling(21).std() * np.sqrt(252) * 100)
        .loc[trend_from:]
        .tolist(),
    }
    return Risk(
        nav=float(nav.iloc[-1]),
        day_pnl=float(nav.iloc[-1] - nav.iloc[-2]),
        day_pct=float(returns.iloc[-1] * 100),
        var95=float(-np.quantile(r, 0.05) * nav.iloc[-1]),
        beta=float(r.cov(b) / b.var()),
        sharpe=float(r.mean() / r.std() * np.sqrt(252)),
        max_drawdown=float((dd.loc[start:] / 1).min() * 100),
        volatility=float(r.std() * np.sqrt(252) * 100),
        trends=trends,
    )


def correlations(market: Market, count: int = 10, days: int = 90) -> pd.DataFrame:
    """Pairwise correlation of daily returns for the largest holdings, long format."""
    top = positions(market)["ticker"].head(count).tolist()
    corr = market.closes[top].pct_change().iloc[-days:].corr().round(2)
    long = (
        corr.rename_axis("y")
        .reset_index()
        .melt(id_vars="y", var_name="x", value_name="correlation")[
            ["x", "y", "correlation"]
        ]
    )
    return long


def sector_active(market: Market) -> pd.DataFrame:
    """Fund vs benchmark weight per sector, in percentage points."""
    table = positions(market)
    fund = table.groupby("sector")["weight"].sum() * 100
    df = pd.DataFrame(
        {"sector": SECTORS, "fund": fund.reindex(SECTORS, fill_value=0).round(1)}
    )
    df["benchmark"] = df["sector"].map(BENCHMARK_WEIGHTS)
    df["active"] = (df["fund"] - df["benchmark"]).round(1)
    # Largest overweight on top of a horizontal bar chart.
    return df.sort_values("active").reset_index(drop=True)


def security_stats(market: Market, ticker: str) -> dict[str, float]:
    """Price, change, 52-week range, beta, and position figures for one ticker."""
    close = market.closes[ticker]
    returns = close.pct_change().dropna()
    bench = market.benchmark.pct_change().dropna()
    year = close.iloc[-252:]
    holding = market.holdings.loc[ticker].to_dict()
    shares = float(holding["shares"])
    cost = float(holding["cost_basis"])
    last = float(close.iloc[-1])
    nav = float(nav_series(market).iloc[-1])
    return {
        "price": last,
        "day_pct": float((close.iloc[-1] / close.iloc[-2] - 1) * 100),
        "high_52w": float(year.max()),
        "low_52w": float(year.min()),
        "beta": float(
            returns.iloc[-252:].cov(bench.iloc[-252:]) / bench.iloc[-252:].var()
        ),
        "vol": float(returns.iloc[-63:].std() * np.sqrt(252) * 100),
        "shares": shares,
        "market_value": shares * last,
        "weight": shares * last / nav * 100,
        "pnl": (last - cost) * shares,
        "cost_basis": cost,
    }
