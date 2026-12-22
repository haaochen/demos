# Atlas control tower

**Live demo:** [fleet-logistics-demo.streamlit.app](https://fleet-logistics-demo.streamlit.app/)

A map-first logistics dashboard for a fictional European freight network: eight hubs, five
carriers, ~6,900 synthetic shipments over 60 days, and their on-time performance and exceptions.

## What it shows

- A filter toolbar bound to the URL (pickup date range with quick-select presets, carrier pills,
  a status and mode popover, a reset) with a summary caption under the title.
- KPI cards with sparklines: on-time rate, shipments in transit and delayed right now, transit time.
- A pydeck network map (lanes as arcs, hubs as dots or 3D columns). Clicking a hub or lane
  cross-filters every card, shows a removable chip, and writes `?hub=` / `?to=` to the URL.
- A hub rail that switches between a hub table and the selected hub's daily pickups, plus a lane
  leaderboard (busiest or at risk).
- ECharts: on-time rate per carrier against the 90% target, delivery-vs-promise histogram, and a
  hub → carrier → status sankey whose clicks filter the exceptions table.
- An exceptions table with status and issue badges, trip progress, and a `ButtonColumn` that opens
  a shipment journey drawer (route map, facts, scan events as `st.status` steps).
- Layout-first loading: card frames and skeletons paint first, cards load in parallel fragments,
  and the map fills its reserved slot at the end of the run.
- A dual light/dark theme (Manrope, deep blue, orange highlight) with validated chart palettes.

## Run it

```bash
pip install -r requirements.txt
streamlit run streamlit_app.py
pytest tests
```

`requirements.txt` pins a preview build of Streamlit with the latest ECharts theme defaults and
layout fixes. Switch to a release once one ships them.

`data.py` generates the mock data (`SIMULATED_LATENCY_S` makes the skeletons visible), and
`charts.py` builds the map and chart specs.
