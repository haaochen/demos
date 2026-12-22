# Verdant sustainability report

**Live demo:** [sustainability-report-demo.streamlit.app](https://sustainability-report-demo.streamlit.app/)

An interactive annual sustainability report for a fictional manufacturer with six sites: emissions
by scope, energy use, grid carbon intensity, site benchmarks, and a pathway to net zero by 2040.
It reads like a long-form report (centered layout, numbered chapters, unframed figures) rather
than a tile wall. All data is synthetic.

## What it shows

- An editorial dual light/dark theme from `.streamlit/config.toml` only: Newsreader headings,
  Public Sans body, paper tones, and color-blind-checked chart palettes
- Report filters (year, sites) and the scope tabs bound to the URL; a sidebar table of contents
- Layout-first loading: headings and text paint first, `st.skeleton` holds every figure, and the
  figures load in `@st.fragment(parallel=True)`
- ECharts: a sunburst you click to drill into a category, stacked bars with a baseline line,
  stacked areas with milestone annotations, a sankey (with media queries for phones), a calendar
  heatmap, a benchmark radar driven by dataframe row selection, and a Monte Carlo fan chart
- A scenario explorer: presets and six levers, bound to the URL, rerun only their fragment
- A methodology drawer (`@st.dialog(position="right")`) and a deferred zip download

## Run it

```bash
pip install -r requirements.txt
streamlit run streamlit_app.py
pytest tests
```

`requirements.txt` pins a preview build of Streamlit with the latest ECharts theme defaults and
layout fixes. Switch to a release once one ships them.

`data.py` holds the generator and the pathway model, `charts.py` the ECharts options, and
`components.py` the methodology drawer and copy helpers.
