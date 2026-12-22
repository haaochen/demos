# Lumen · product analytics

**Live demo:** [lumen-analytics-demo.streamlit.app](https://lumen-analytics-demo.streamlit.app/)

Product analytics for a fictional collaboration app (web, iOS, Android; Free, Pro, Team; six
months of mock data), built with native Streamlit only: no custom CSS, HTML, or components.

- **Top navigation + shared toolbar**: `st.navigation(position="top")`; the entrypoint draws the
  header and URL-bound filters (date presets, platform, plan and country popover) before `page.run()`.
- **Overview**: certified KPIs with sparklines, an ECharts brush on active users that drives the
  breakdown card, a north-star goal card, ⋮ menus with a "What's measured" drawer.
- **Funnels**: a clickable funnel that opens a drop-off drawer, a `ButtonColumn` drill-down,
  per-platform small multiples, time to convert.
- **Retention**: a cohort triangle heatmap; a click highlights that cohort's curve.
- **Features**: an adoption vs. engagement bubble map with quadrants, launch-target bullets, and a
  table with badge, progress, sparkline, and button columns.
- **Layout-first loading** with skeletons and parallel fragments (`SIMULATED_LATENCY_S` in `data.py`).
- **Theme**: dual light/dark violet (Sora + Inter), CVD-checked palettes; platforms keep one color.

## Run it

```bash
pip install -r requirements.txt
streamlit run streamlit_app.py
pytest tests
```

`requirements.txt` pins a preview build of Streamlit with the latest ECharts theme defaults and
layout fixes. Switch to a release once one ships them.

All data is synthetic (`data.py`); `SIMULATED_LATENCY_S` makes the skeletons visible.
