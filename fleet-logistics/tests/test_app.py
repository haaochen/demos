"""Headless checks for Atlas. Run with ``pytest tests`` from the app folder."""

from __future__ import annotations

from pathlib import Path

import pytest

from streamlit.testing.v1 import AppTest

APP = str(Path(__file__).parent.parent / "streamlit_app.py")


@pytest.fixture
def at() -> AppTest:
    return AppTest.from_file(APP, default_timeout=30).run()


def test_control_tower_renders(at: AppTest) -> None:
    assert not at.exception
    assert [m.label for m in at.metric] == [
        "On-time delivery",
        "In transit now",
        "Delayed now",
        "Avg. transit time",
    ]


def test_carrier_filter_shows_in_the_summary(at: AppTest) -> None:
    at.pills(key="carriers").set_value(["Nordline"]).run()
    assert not at.exception
    assert any("Nordline" in c.value for c in at.caption)


def test_map_and_lane_controls_rerun_cleanly(at: AppTest) -> None:
    at.segmented_control(key="map_view").set_value("3D").run()
    at.segmented_control(key="lane_ranking").set_value("At risk").run()
    assert not at.exception


def test_shared_hub_link_focuses_the_page() -> None:
    at = AppTest.from_file(APP, default_timeout=30)
    at.query_params["hub"] = "Milan"
    at.run()
    assert not at.exception
    texts = [c.value for c in at.caption] + [m.value for m in at.markdown]
    assert any("Milan" in text for text in texts)
