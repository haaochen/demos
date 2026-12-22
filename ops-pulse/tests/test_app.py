"""Headless checks for Pulse. Run with ``pytest tests`` from the app folder."""

from __future__ import annotations

from pathlib import Path

import pytest

from streamlit.testing.v1 import AppTest

APP = str(Path(__file__).parent.parent / "streamlit_app.py")


@pytest.fixture
def at() -> AppTest:
    return AppTest.from_file(APP, default_timeout=30).run()


def test_console_renders(at: AppTest) -> None:
    assert not at.exception
    labels = [m.label for m in at.metric]
    assert labels[:4] == [
        "Requests / s",
        "p99 latency",
        "Error rate",
        "Availability · 30d",
    ]
    # One card per service on the wall.
    assert len([b for b in at.button if str(b.key).startswith("focus_")]) == 12


def test_filters_rerun_cleanly(at: AppTest) -> None:
    at.segmented_control(key="region").set_value("eu-west").run()
    at.segmented_control(key="window").set_value("6h").run()
    assert not at.exception


def test_focus_button_filters_the_page(at: AppTest) -> None:
    at.button(key="focus_kyc").click().run()
    assert not at.exception
    assert at.selectbox(key="service").value == "kyc"
    # A second click returns to all services.
    at.button(key="focus_kyc").click().run()
    assert at.selectbox(key="service").value == "All services"


def test_pause_freezes_the_clock(at: AppTest) -> None:
    at.toggle(key="live").set_value(False).run()
    assert not at.exception
    assert at.session_state.paused_at is not None
