# Meridian: portfolio terminal

**Live demo:** [portfolio-terminal-demo.streamlit.app](https://portfolio-terminal-demo.streamlit.app/)

A dark, dense markets terminal for a fictional multi-asset fund (25 holdings, two years of daily
OHLCV from a seeded factor model, a 70/30 benchmark). Native Streamlit only: no custom CSS.

## What it shows

- A bento terminal on `st.grid` with pixel rows and spanning `st.card` panels
- A command bar: ticker search bound to the URL, timeframe buttons with keyboard shortcuts
  (`1` `3` `6` `Y` `Shift+Y` `2`), `T` to trade the selected holding, and a ⋮ menu
- Layout-first loading: every frame and skeleton paints, then one cached load fills them in place
- `st.echarts_chart`: candlesticks over volume (two grids, one zoom), a selectable holdings treemap
  that drives the chart and the details panel, fund vs. benchmark over its drawdown, a correlation
  heatmap, and diverging active-weight bars
- Risk tiles and a watchlist strip of `st.metric` sparklines, colored a color-blind-safe
  blue and orange through the theme's `greenColor` / `redColor`
- A positions table with sparklines, P&L coloring, and a `ButtonColumn` menu that opens a details
  drawer or an order ticket (`st.form` with validation, toast, and a session blotter)

## Run it

```bash
pip install -r requirements.txt
streamlit run streamlit_app.py
pytest tests
```

`requirements.txt` pins a preview build of Streamlit with the latest ECharts theme defaults and
layout fixes. Switch to a release once one ships them.

`data.SIMULATED_LATENCY_S` delays the load so the skeletons show; set it to 0 or replace
`data.load_market` with your feeds.
