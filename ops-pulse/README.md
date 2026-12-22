# Pulse · Service health

**Live demo:** [ops-pulse-demo.streamlit.app](https://ops-pulse-demo.streamlit.app/)

A live SRE console for a fictional payments platform: 12 services in three regions, two open
incidents, and a 30-day error budget. Every number is computed from the clock with seeded noise,
so all viewers see the same values and the charts stream as time passes.

## What it shows

- A locked dark mission-control theme from `.streamlit/config.toml` (Space Grotesk, Inter,
  JetBrains Mono, an electric-blue accent, validated chart palettes, a heat ramp for latency).
- A live bento built with `st.grid(row_height=...)` and spanning cells in an
  `@st.fragment(run_every="2s")`. The Live toggle pauses it by redecorating the fragment without
  `run_every`, and freezes the clock so every chart shows the same moment.
- ECharts throughput and p99 streams with an SLO line, an error-budget gauge, errors by class, a
  latency heatmap (click a cell to focus the page on that service), and incident Gantt lanes.
- A services wall that refreshes every 10 seconds in a parallel fragment, with focus buttons.
- An alerts table with severity, status, and tag badges, a budget-burn bar, and an Investigate
  button that opens an incident drawer: summary, related metrics, a runbook timeline built from
  `st.status(type="step")`, and an Acknowledge action.
- Region, service, and window filters bound to the URL; layout-first loading for the slow
  incident API (`SIMULATED_LATENCY_S` in `data.py`).

## Run it

```bash
pip install -r requirements.txt
streamlit run streamlit_app.py
pytest tests
```

`requirements.txt` pins a preview build of Streamlit with the latest ECharts theme defaults and
layout fixes. Switch to a release once one ships them.

All data is synthetic and computed from the clock; `data.py` holds the generator and
`SIMULATED_LATENCY_S` for the slow incident API.
