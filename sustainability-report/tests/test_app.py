"""Headless checks for Verdant. Run with ``pytest tests`` from the app folder."""

from __future__ import annotations

from pathlib import Path

import pytest

from streamlit.testing.v1 import AppTest
from streamlit.testing.v1.element_tree import Metric

APP = str(Path(__file__).parent.parent / "streamlit_app.py")


@pytest.fixture
def at() -> AppTest:
    return AppTest.from_file(APP, default_timeout=30).run()


def metric(at: AppTest, label: str) -> Metric:
    return next(m for m in at.metric if m.label == label)


def test_report_renders(at: AppTest) -> None:
    assert not at.exception
    labels = [m.label for m in at.metric]
    assert labels[:4] == [
        "Total emissions",
        "Scope 1+2",
        "Renewable power",
        "Energy intensity",
    ]


def test_accelerated_preset_closes_more_of_the_gap(at: AppTest) -> None:
    committed = metric(at, "Left in 2040").value
    at.pills(key="preset").set_value("Accelerated").run()
    assert not at.exception
    # The preset moves every lever, through its callback.
    assert at.slider(key="renewables_2030").value == 100
    accelerated = metric(at, "Left in 2040").value
    assert float(accelerated.split()[0]) < float(committed.split()[0])


def test_site_and_year_filters_rerun_cleanly(at: AppTest) -> None:
    at.pills(key="sites").set_value(["Rotterdam", "Lyon"]).run()
    at.selectbox(key="year").set_value(2023).run()
    assert not at.exception
