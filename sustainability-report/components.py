"""Report chrome: the methodology drawer, the table of contents, and copy helpers."""

from __future__ import annotations

import streamlit as st

import data

CHAPTERS = {
    "emissions": "Where our emissions come from",
    "energy": "How we use energy",
    "grid": "When the grid is cleanest",
    "sites": "Site by site",
    "pathway": "Pathway to net zero",
    "about": "About this report",
}


def table_of_contents() -> None:
    st.markdown(
        "\n".join(
            f"{i}. [{title}](#{anchor})" for i, (anchor, title) in enumerate(CHAPTERS.items(), 1)
        )
    )


def chapter(anchor: str, number: int, intro: str) -> None:
    """Chapter heading with a numbered overline and a short introduction."""
    st.space("large")
    st.caption(f"Chapter {number}")
    st.header(CHAPTERS[anchor], anchor=anchor)
    st.markdown(intro)


def pct(value: float, *, signed: bool = True) -> str:
    return f"{value:+.0%}" if signed else f"{value:.0%}"


def trend_badge(change: float) -> str:
    """Inline badge for a change in emissions (a cut is good news)."""
    if change <= 0:
        return f":green-badge[:material/trending_down: {pct(change)} since {data.BASELINE_YEAR}]"
    return f":orange-badge[:material/trending_up: {pct(change)} since {data.BASELINE_YEAR}]"


@st.dialog("Methodology", position="right", width="medium", icon=":material/menu_book:")
def methodology_drawer() -> None:
    st.markdown(
        "This report follows the **GHG Protocol** Corporate Standard and its Scope 2 and "
        "Scope 3 guidance. Figures cover the financial year January to December."
    )
    st.table(
        {
            ":material/domain: Boundary": "Operational control, six manufacturing sites",
            ":material/bolt: Scope 2 method": "Market-based (location-based in the appendix)",
            ":material/local_shipping: Scope 3": "Categories 1, 4, 6, 7, 11, 12, plus waste",
            ":material/flag: Baseline": f"{data.BASELINE_YEAR}, recalculated for acquisitions",
            ":material/target: Targets": f"−42% scope 1+2 by {data.INTERIM_TARGET_YEAR}, "
            f"net zero by {data.NET_ZERO_YEAR}",
            ":material/verified: Assurance": ":green-badge[Limited assurance] by an independent auditor",
        },
        border="horizontal",
        alt="Reporting boundary, methods, targets, and assurance",
    )
    st.subheader("Emission factors", anchor=False)
    st.table(
        {
            "Natural gas": f"{data.GAS_FACTOR:.3f} t CO₂e per MWh",
            "Fleet diesel": f"{data.FLEET_FACTOR:.3f} t CO₂e per MWh",
            "Grid electricity": "Supplier- or residual-mix factor per market",
            "PPAs and certificates": "0 t CO₂e per MWh when bundled with retired certificates",
        },
        border="horizontal",
        alt="Emission factors used in this report",
    )
    st.subheader("Pathway model", anchor=False)
    st.markdown(
        "The scenario explorer runs 600 simulations per lever setting. Each draws production "
        "growth (2.2% ± 1.2% a year), grid decarbonization (3.5% ± 1.5% a year), and how fully "
        "the programs deliver (90% ± 12%). Bands show the middle 50% and 80% of outcomes. "
        "Carbon removals count only toward the net-zero year, not the interim target."
    )
    st.caption("All figures are synthetic and for demonstration only.")
