# Atlas Observatory

**[Open the interactive Atlas →](https://mjnolan37.github.io/vd-cloud/)**

**Public preview — synthetic data.** The full QQQ/TQQQ edition is maintained locally while permission to publish historical market observations is reviewed. The public display uses seeded fictional instruments SIM-3X and SIM-1X; their prices, volumes and dates are illustrative and are not actual ETF observations or exchange sessions.

Atlas grew from [V&D Cloud's Ichimoku-inspired research](../README.md#research-question-and-motivation). That study found readable descriptive regimes but did not establish predictive validity. The Atlas brings those lessons into an interactive market observatory.

## What you can explore

- Common-starting-value performance comparison and an optional ideal daily-compounded 3× benchmark.
- 20-observation annualized realized volatility and correlation distance in basis points.
- A state-frequency heatmap, historical state scatter and rolling volume.
- Learning insights with possible explanations, counterchecks and limits.

Correlation distance is one minus rolling return correlation, not leverage tracking error or cross-sectional dispersion. Zones describe observed conditions and are not validated forecasts. Distance buckets use prior observations only; early uncalibrated observations are excluded from the heatmap.

## Reproduce the public preview

Install [requirements](../requirements.txt) in an isolated Python environment. From the repository root:

```powershell
python scripts/build_synthetic_atlas.py
```

The seeded generator makes fictional price paths and volumes without a market-data request, applies the notebook's calculation cells, and renders [the dashboard](index.html). Its synthetic metrics are in [metrics.csv](../results/atlas_observatory/metrics.csv); snapshot metadata identifies the data as synthetic. The web preview loads Plotly from its CDN. Add `--offline-copy` to create a self-contained offline HTML in the ignored data directory.

## Local research edition

[The notebook](atlas_observatory.ipynb) runs locally using Yahoo Finance via yfinance, subject to applicable provider terms. It saves real-data HTML and snapshot metadata under ignored `data/atlas-local/`; no local market data or account information is served by the public preview. Do not commit real market observations without appropriate permission. The older empirical research findings and dated validation records describe the original study, not this fictional demo.

## Publishing

The existing Pages workflow publishes the saved `atlas/index.html` at the unchanged URL. It does not fetch market data. The public real-data release is in preparation pending permission.
