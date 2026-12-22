"""Headless checks for Lumen. Run with ``pytest tests`` from the app folder."""

from __future__ import annotations

from pathlib import Path

import pytest

from streamlit.testing.v1 import AppTest

APP = str(Path(__file__).parent.parent / "streamlit_app.py")
PAGES = ["app_pages/funnels.py", "app_pages/retention.py", "app_pages/features.py"]


@pytest.fixture
def at() -> AppTest:
    return AppTest.from_file(APP, default_timeout=30).run()


def test_overview_renders(at: AppTest) -> None:
    assert not at.exception
    labels = [m.label for m in at.metric]
    assert any(label.startswith("Daily active users") for label in labels)
    assert "New signups" in labels


def test_platform_filter_shows_in_the_summary(at: AppTest) -> None:
    at.segmented_control(key="platform").set_value("iOS").run()
    assert not at.exception
    assert any("iOS" in c.value for c in at.caption)


@pytest.mark.parametrize("page", PAGES)
def test_every_page_renders(at: AppTest, page: str) -> None:
    at.switch_page(page).run()
    assert not at.exception
    assert at.metric


def test_filters_follow_the_user_across_pages(at: AppTest) -> None:
    at.pills(key="plans").set_value(["Pro"]).run()
    at.switch_page("app_pages/retention.py").run()
    assert not at.exception
    assert at.pills(key="plans").value == ["Pro"]
