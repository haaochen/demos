"""Headless checks for Meridian. Run with ``pytest tests`` from the app folder."""

from __future__ import annotations

from pathlib import Path

import pytest

from streamlit.testing.v1 import AppTest

APP = str(Path(__file__).parent.parent / "streamlit_app.py")


@pytest.fixture
def at() -> AppTest:
    return AppTest.from_file(APP, default_timeout=30).run()


def test_terminal_renders(at: AppTest) -> None:
    assert not at.exception
    labels = [m.label for m in at.metric]
    # The watchlist strip, then the risk tiles.
    assert labels[:8] == ["QTX", "LMNS", "ARCP", "SOLR", "GNMX", "TBND", "GLDX", "ENRX"]
    assert "Max drawdown" in labels
    assert len(at.dataframe) >= 1  # Positions


@pytest.mark.parametrize("timeframe", ["1M", "YTD", "2Y"])
def test_timeframe_buttons(at: AppTest, timeframe: str) -> None:
    at.button(key=f"tf_{timeframe}").click().run()
    assert not at.exception
    assert at.session_state.timeframe == timeframe
    assert any(f"{timeframe} view" in c.value for c in at.caption)


def test_ticker_search_drives_the_chart(at: AppTest) -> None:
    at.selectbox(key="ticker").set_value("TBND").run()
    assert not at.exception
    assert at.session_state.ticker == "TBND"
    # The details panel describes the bond fund.
    assert "Fixed income" in at.table[0].value.to_string()
