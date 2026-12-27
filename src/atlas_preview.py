"""Compact, self-contained Atlas presentation from previously calculated metrics."""
from __future__ import annotations

from datetime import datetime, timezone
import hashlib
from html import escape
import json
from pathlib import Path
from zoneinfo import ZoneInfo

import numpy as np
import pandas as pd
import plotly.graph_objects as go
from plotly.offline import get_plotlyjs

CAPTIONS = {
    "price": ("Normalized adjusted price", "Both {target} and {benchmark} use split- and distribution-adjusted prices. Each starts at 100 at its own final adjusted close of {base_year}: 150 means a 50% adjusted gain; 90 means a 10% loss. Compare performance, not dollar prices. Daily-reset leverage does not imply three times the return over longer periods."),
    "volatility": ("Realized volatility", "Standard deviation of {target}’s daily returns over the 20 trading days ending on each date, scaled to an annual rate (×√252). Higher readings mean larger daily swings: 40% corresponds to a daily-return standard deviation of about 2.5%, not an average or predicted daily move. It measures variability, not a 40% gain or loss."),
    "distance": ("Correlation distance from {benchmark}", "How far the 20-day daily-return correlation is from perfect positive alignment, in basis points (bp). Zero means perfect correlation; 2 bp means 99.98% correlation; 10 bp means 99.90%. Higher means weaker alignment, not a price loss or leverage tracking error."),
    "heatmap": ("State-frequency heatmap", "Each cell pairs a {target} volatility band with a band of correlation distance from {benchmark} and shows the share of included days with that combination. A cell showing 25% means the combination occurred on 25 of every 100 included days. Brighter means more common, not better conditions or a stronger forecast."),
    "state": ("Current state in historical context", "Each dot is one trading day, measured using its trailing 20-day window. Right means more volatile {target} returns; higher means weaker alignment with {benchmark} (2 bp of distance = 99.98% correlation). The highlighted dot is the latest observed state, not a forecast or price direction."),
    "volume": ("Rolling volume", "{target} shares traded per day, averaged over the 20 trading days ending on each date. A bar at 50M means an average of 50 million shares each day, not $50 million or the total over 20 days."),
}

# Heatmap volatility bands: pd.cut(bins=[0, .40, .70, 1., inf], include_lowest=True) is right-closed.
VOL_BAND_LABELS = {"Low": "Low ≤40%", "Medium": "Medium 40–70%", "High": "High 70–100%", "Very High": "Very High >100%"}

CONFIG = {"responsive": True, "displaylogo": False, "displayModeBar": True,
          "scrollZoom": False, "doubleClick": "reset",
          "modeBarButtons": [["zoom2d", "pan2d", "zoomIn2d", "zoomOut2d", "resetScale2d", "toImage"]],
          "toImageButtonOptions": {"height": None, "width": None, "scale": 2}}


def build_charts(metrics, target="TQQQ", benchmark="QQQ"):
    if metrics.empty or not metrics.index.is_monotonic_increasing or not metrics.index.is_unique:
        raise ValueError("Dashboard metrics need a nonempty, unique, increasing date index.")
    required = {"Benchmark_Price_Index", "Ideal_3x_Index", "Target_Daily_Return",
                "Benchmark_Daily_Return", "Outgoing_Target_Return", "Outgoing_Benchmark_Return",
                "Outgoing_Date", "Rolling_Beta"}
    if not required.issubset(metrics.columns):
        raise ValueError("Learning metrics missing; run the updated Atlas notebook to regenerate metrics.")
    dates = metrics.index.strftime("%Y-%m-%d")
    charts = {}
    chart_specs = [("price", "Price_Index", "Price index", "#a6a4ff", None),
                   ("volatility", "Realized_Vol", "Annualized volatility", "#ffb17a", ".0%"),
                   ("distance", "Dispersion_Proxy", "Correlation distance (bp)", "#63d9c4", ".1f"),
                   ("volume", "Rolling_Volume", "Shares / day", "#65bad8", "~s")]
    for key, column, title, color, tickformat in chart_specs:
        trace = (go.Bar(x=dates, y=metrics[column], marker_color=color, opacity=.8,
                        hovertemplate="%{x|%d %b %Y}<br>20-day average: %{y:,.0f} shares<extra></extra>")
                 if key == "volume" else go.Scatter(x=dates, y=metrics[column] * 10000 if key == "distance" else metrics[column], mode="lines",
                        line={"color": color, "width": 1.8},
                        hovertemplate=("%{x|%d %b %Y}<br>" + title + ": %{y:" +
                                       (".1%" if key == "volatility" else ".2f" if key == "distance" else ".1f") + "}" + (" bp" if key == "distance" else "") + "<extra></extra>")))
        fig = go.Figure(trace)
        fig.update_xaxes(type="date", tickmode="auto", nticks=8, tickformatstops=[
            {"dtickrange": [None, "M1"], "value": "%d %b"},
            {"dtickrange": ["M1", None], "value": "%b"},
        ])
        fig.update_yaxes(title_text=title, tickformat=tickformat, rangemode="tozero" if key != "price" else "normal")
        if key == "price":
            fig.data[0].update(name=target, hovertemplate="%{y:.2f}<extra>" + target + "</extra>")
            fig.add_trace(go.Scatter(x=dates, y=metrics.Benchmark_Price_Index, mode="lines",
                name=benchmark, line={"color":"#63d9c4","width":1.8,"dash":"dash"},
                hovertemplate="%{y:.2f}<extra>" + benchmark + "</extra>"))
            fig.add_trace(go.Scatter(x=dates, y=metrics.Ideal_3x_Index, mode="lines",
                name=f"Ideal daily 3x {benchmark}", line={"color":"#f0c36a","width":1.7,"dash":"dot"},
                visible=False, hovertemplate="%{y:.2f}<extra>Ideal daily 3x " + benchmark + "</extra>"))
            fig.update_layout(legend={"orientation":"h","y":1.04,"x":0,"yanchor":"bottom",
                                      "itemclick":False,"itemdoubleclick":False})
            fig.add_hline(y=100, line_dash="dot", line_color="#7a8798", line_width=1)
        charts[key] = fig

    heat = (metrics.groupby(["Vol_Bucket", "Disp_Bucket"], observed=False).size().unstack(fill_value=0)
            .reindex(index=["Low", "Medium", "High", "Very High"],
                     columns=["Very Low", "Low", "Medium", "High"], fill_value=0))
    calibrated = int(heat.to_numpy().sum())
    # Calendar-year calibration needs 20 prior observations. Still show all other
    # metrics in January, rather than manufacturing a zero-frequency heatmap.
    heat_pct = heat / calibrated * 100 if calibrated else heat.astype(float) * np.nan
    charts["heatmap"] = go.Figure(go.Heatmap(
        x=list(heat_pct.columns), y=[VOL_BAND_LABELS[label] for label in heat_pct.index], z=heat_pct.to_numpy(),
        text=np.round(heat_pct.to_numpy(), 1), texttemplate="%{text:.1f}%",
        colorscale=[[0,"#18233a"],[.35,"#285b83"],[.7,"#40a8a7"],[1,"#e3ce72"]],
        showscale=False, xgap=2, ygap=2,
        hovertemplate="Volatility: %{y}<br>Correlation-distance bucket: %{x}<br>%{z:.1f}% of included days<extra></extra>"))
    if not calibrated:
        charts["heatmap"].add_annotation(x=.5,y=.5,xref="paper",yref="paper",
            text="Not yet calibrated: at least 20 earlier observations needed",showarrow=False,
            font={"color":"#b5d8ef","size":12})
    charts["heatmap"].update_xaxes(title_text=f"{target}–{benchmark} distance bucket", fixedrange=True)
    charts["heatmap"].update_yaxes(title_text=f"{target} volatility bucket", fixedrange=True)

    trail = metrics.tail(20)
    older = metrics.iloc[:-len(trail)]
    state = go.Figure()
    hover = "%{text}<br>Volatility: %{x:.1%}<br>Correlation distance: %{y:.2f} bp<extra></extra>"
    state.add_trace(go.Scatter(x=older.Realized_Vol, y=older.Dispersion_Proxy * 10000,
                    mode="markers", marker={"size": 5, "color": "#7c8799", "opacity": .32},
                    name="Earlier this year", text=older.index.strftime("%d %b %Y"), hovertemplate=hover))
    # Discrete observations in state space: no misleading continuous trajectory.
    state.add_trace(go.Scatter(x=trail.Realized_Vol, y=trail.Dispersion_Proxy * 10000,
                    mode="markers", name="Recent 20 sessions", text=trail.index.strftime("%d %b %Y"),
                    hovertemplate=hover, marker={"size": 8, "color": list(range(len(trail))),
                    "colorscale": [[0, "#426f96"], [1, "#63d9c4"]], "showscale": False,
                    "line": {"color": "#101825", "width": .8}}))
    if len(trail) > 1:
        state.add_trace(go.Scatter(x=[trail.Realized_Vol.iloc[0]], y=[trail.Dispersion_Proxy.iloc[0] * 10000],
                        mode="markers+text", showlegend=False, text=[trail.index[0].strftime("%d %b")],
                        textposition="top left", textfont={"size":11,"color":"#a6bdd5"},
                        marker={"symbol":"circle-open","size":12,"color":"#aac5df","line":{"width":2}},
                        hovertemplate=hover))
    state.add_trace(go.Scatter(x=[metrics.Realized_Vol.iloc[-1]], y=[metrics.Dispersion_Proxy.iloc[-1] * 10000],
                    mode="markers+text", name="Latest", text=[metrics.index[-1].strftime("%d %b")],
                    textposition="top right", textfont={"size":12,"color":"#f7faff"},
                    marker={"symbol": "diamond", "size": 13, "color": "#f7faff",
                            "line": {"color": "#101825", "width": 1.5}}, hovertemplate=hover))
    state.update_xaxes(title_text=f"{target} annualized volatility", tickformat=".0%")
    state.update_yaxes(title_text=f"Distance from {benchmark} (bp)", tickformat=".1f")
    state.update_layout(showlegend=True, hovermode="closest",
                        legend={"orientation": "h", "y": 1.08, "x": 0,
                                "font": {"size": 10}, "yanchor": "bottom"})
    charts["state"] = state

    for key, fig in charts.items():
        fig.update_layout(template="plotly_dark", autosize=True,
                          paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(0,0,0,0)",
                          font={"family": "Arial, sans-serif", "size": 11, "color": "#c5d1df"},
                          hoverlabel={"bgcolor":"#152334","bordercolor":"#5c748a","font":{"color":"#f1f6fc"}},
                          margin={"l": 58, "r": 14, "t": 28 if key in ("state", "price") else 16,
                                  "b": 40 if key in ("state", "heatmap") else 23},
                          showlegend=key in ("state", "price"), hovermode="closest" if key in ("heatmap","state") else "x unified")
        fig.update_xaxes(gridcolor="#263141", zeroline=False, automargin=True)
        fig.update_yaxes(gridcolor="#263141", zeroline=False, automargin=True)
    return charts


def learning_observations(metrics, target, benchmark):
    """Deterministic, descriptive prompts based on the reviewed snapshot; no inference of causes."""
    last = metrics.iloc[-1]
    actual = last.Price_Index - 100
    benchmark_ytd = last.Benchmark_Price_Index - 100
    ideal = last.Ideal_3x_Index - 100
    naive = 3 * benchmark_ytd
    # Difference in changes from the common base, expressed in percentage points.
    compounding = ideal - naive
    gap = actual - ideal
    relative_gap = last.Price_Index / last.Ideal_3x_Index - 1
    cards = [
        ("Path-dependent performance",
         f"{target} {actual:+.2f}%; {benchmark} {benchmark_ytd:+.2f}%; ideal daily 3x {benchmark} {ideal:+.2f}%. "
         f"Daily compounding changes the naive 3x full-period return ({naive:+.2f}%) by {compounding:+.2f} percentage points.",
         "Daily leverage is applied to changing wealth. Alternating gains and losses can reduce compounded returns; sustained trends can amplify them.",
         "Toggle the ideal line above. When do the actual and ideal paths separate? Would a different path with the same endpoint produce a different result?"),
        ("Actual versus ideal daily 3x",
         f"Actual {target} is {gap:+.2f} percentage points versus the frictionless {benchmark}-based path "
         f"({relative_gap:+.2%} relative to ideal ending wealth).",
         "This is an unexplained comparison gap, not a measured financing cost or an official tracking-error figure. "
         "The frictionless proxy excludes financing and fund expenses; QQQ market prices are not the official Nasdaq-100 benchmark or TQQQ NAV. "
         "Pricing, distributions, benchmark differences and implementation may also contribute.",
         "Reconcile daily NAV total returns with the correct index and fund expense/financing data before attributing the gap. "
         "Could the result change if market prices were replaced by NAV?"),
    ]
    daily = metrics[["Target_Daily_Return", "Benchmark_Daily_Return"]]
    # Only describe full-year daily attribution if observed return factors reconcile with both endpoints.
    if (daily.notna().all().all() and (1+daily.Target_Daily_Return > 0).all()
            and (1+3*daily.Benchmark_Daily_Return > 0).all()
            and np.isclose((1+daily.Target_Daily_Return).prod(),last.Price_Index/100,rtol=1e-10,atol=1e-12)
            and np.isclose((1+3*daily.Benchmark_Daily_Return).prod(),last.Ideal_3x_Index/100,rtol=1e-10,atol=1e-12)):
        log_gap = np.log1p(daily.Target_Daily_Return)-np.log1p(3*daily.Benchmark_Daily_Return)
        by_month = log_gap.groupby(log_gap.index.to_period("M")).sum()
        residual = daily.Target_Daily_Return-3*daily.Benchmark_Daily_Return
        date = residual.abs().idxmax()
        worst = by_month.idxmin()
        message = (f"Actual daily return was below the ideal on {(residual < 0).sum()} of {len(daily)} days "
                   f"(median difference {residual.median()*10000:+.2f} bp of daily return), "
                   f"and relative wealth declined in {(by_month < 0).sum()} of {len(by_month)} observed calendar months. "
                   f"The largest absolute daily return difference was "
                   f"{residual.loc[date]*100:+.2f} percentage points on {date.strftime('%d %b %Y')}. "
                   f"The month with the lowest relative wealth contribution was {worst.strftime('%B %Y')} "
                   f"({np.expm1(by_month.loc[worst]):+.2%} actual versus ideal, for that month's observed days).")
        title,evidence,explanation,question = cards[1]
        cards[1] = (title,evidence+" "+message,explanation,question)
    recent = metrics.tail(20)
    first = recent.iloc[0]
    beta = f"{last.Rolling_Beta:.3f}" if np.isfinite(last.Rolling_Beta) else "unavailable"
    state = (f"Over the last {len(recent)} displayed observations, annualized volatility changed from "
             f"{first.Realized_Vol:.1%} to {last.Realized_Vol:.1%}; correlation distance from "
             f"{first.Dispersion_Proxy*10000:.2f} to {last.Dispersion_Proxy*10000:.2f} bp. "
             f"Latest daily-return correlation is {last.Correlation_vs_QQQ:.4%}; rolling beta is {beta}.")
    context = ("Correlation and beta describe different properties: near-perfect correlation does not require equal returns, "
               "and beta measures estimated sensitivity, not cumulative leverage.")
    prompt = "Compare the state scatter with the time series. Does the move reflect new observations, older ones leaving the window, or both?"
    if len(recent) > 1:
        changes = recent.Dispersion_Proxy.diff().dropna()
        if not changes.empty and changes.abs().max() > 0:
            date = changes.abs().idxmax()
            pos = metrics.index.get_loc(date)
            prev, cur = metrics.iloc[pos-1], metrics.iloc[pos]
            date_text = date.strftime("%d %b %Y")
            state += (f" The largest absolute one-observation distance change in this recent window occurred on {date_text}: "
                      f"{prev.Dispersion_Proxy*10000:.2f} to {cur.Dispersion_Proxy*10000:.2f} bp; "
                      f"volatility {prev.Realized_Vol:.1%} to {cur.Realized_Vol:.1%}.")
            vals = [cur.Outgoing_Target_Return, cur.Outgoing_Benchmark_Return, cur.Target_Daily_Return, cur.Benchmark_Daily_Return]
            if pd.notna(cur.Outgoing_Date) and all(np.isfinite(v) for v in vals):
                outgoing = pd.Timestamp(cur.Outgoing_Date).strftime("%d %b %Y")
                context += (f" At that update, {outgoing} left the 20-session window "
                            f"({target} {vals[0]:+.2%}, {benchmark} {vals[1]:+.2%}) and {date_text} entered "
                            f"({target} {vals[2]:+.2%}, {benchmark} {vals[3]:+.2%}). "
                            "This describes the rolling-window replacement; it does not establish a market-regime change.")
    cards.append(("Risk and return alignment", state, context, prompt))
    return cards


def learning_html(metrics, target, benchmark, synthetic=False):
    blocks = []
    for title, evidence, explanation, question in learning_observations(metrics, target, benchmark):
        if synthetic and title == "Actual versus ideal daily 3x":
            title = "Simulated versus ideal daily 3x"
            evidence = evidence.replace("Actual", "Simulated").replace("actual", "simulated")
            explanation = ("The simulated instrument deliberately includes a small drag and independent noise. "
                           "The frictionless comparison illustrates how such residuals accumulate; it is not evidence about a real fund.")
            question = "Try changing the generator's noise and drag assumptions. How do the daily and cumulative gaps respond?"
        blocks.append(f'<article class="learning-card"><h3>{escape(title)}</h3>'
                      f'<p><strong>Observed:</strong> {escape(evidence)}</p>'
                      f'<p><strong>Interpretation to test:</strong> {escape(explanation)}</p>'
                      f'<p><strong>Question:</strong> {escape(question)}</p></article>')
    return ('<section class="learning" aria-labelledby="learning-title"><h2 id="learning-title">Learning insights</h2>'
            '<p class="caption">Generated from this snapshot at each data refresh. Evidence, possible explanations and questions to challenge; '
            'not predictions or trade signals. Uses year-to-date data and a fixed recent 20-observation window, independent of chart zoom.</p>'
            '<div class="learning-grid">' + ''.join(blocks) + '</div>'
            + ('<p class="note">All values are generated from a fictional price path; no real fund inference is possible.</p></section>' if synthetic else
            '<p class="note">Official fund objective and NAV data: ' 
            '<a href="https://www.proshares.com/our-etfs/leveraged-and-inverse/tqqq">ProShares TQQQ</a> &middot; '
            '<a href="https://www.proshares.com/resources/data-downloads">historical NAV downloads</a>. '
            'Official NAV/index reconciliation is not yet performed.</p></section>'))


CSS = """
:root{color-scheme:dark;--bg:#0b1019;--panel:#111a27;--text:#edf3fa;--muted:#9baec2;--edge:#263244}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--text);font:13px/1.4 Arial,sans-serif}
main{max-width:1480px;margin:0 auto;padding:18px 24px 14px}header{display:flex;justify-content:space-between;gap:16px;align-items:flex-start}
h1{font-size:22px;line-height:1.2;margin:0 0 5px;font-weight:600;letter-spacing:-.4px}.sub{color:var(--muted);margin:0;font-size:12px}
.badge{border:1px solid #426d65;background:#15322e;color:#a8e0ca;padding:5px 9px;border-radius:18px;white-space:nowrap;font-size:11px}
.origin{margin:9px 0;color:var(--muted);font-size:12px}.origin summary{cursor:pointer;color:#b5d8ef}.origin p{max-width:100ch;margin:7px 0}.origin a{color:#a8d4f3;text-underline-offset:3px}
.readout{display:flex;flex-wrap:wrap;gap:12px 24px;padding:10px 0 8px}.readout span{color:var(--muted);font-size:11px}.readout strong{color:var(--text);margin-left:6px;font-size:13px;font-weight:500}
.controls{display:flex;gap:6px;align-items:center;flex-wrap:wrap;margin:0 0 10px}.controls .hint{color:var(--muted);font-size:11px;margin-left:7px}
button{background:#1b293b;color:#dce7f4;border:1px solid #35475e;border-radius:5px;padding:4px 9px;font:11px Arial;cursor:pointer}
button:hover,button.active{background:#29435d;border-color:#6994b7}button:focus-visible{outline:2px solid #a6cde9;outline-offset:2px}
.grid{display:grid;grid-template-columns:minmax(0,1fr) minmax(0,1fr);gap:12px}.card{min-width:0;background:var(--panel);border:1px solid var(--edge);border-radius:9px;padding:9px 11px 2px}
.wide{grid-column:1/-1}h2{font-size:13px;font-weight:600;margin:0 0 2px}.caption{font-size:11px;color:var(--muted);line-height:1.35;margin:0;min-height:15px}
.chart{position:relative;width:100%;height:clamp(210px,27vh,300px);min-width:0;min-height:0}
.chart>div,.chart>div>.plotly-graph-div{width:100%;height:100%;min-width:0;min-height:0}
.state-chart,.heatmap-chart{height:clamp(300px,39vh,400px)}.volume-chart{height:clamp(200px,24vh,260px)}
.note{font-size:10px;color:#92a8bc;margin:3px 0 4px}.state-rule{margin:-4px 0 8px}footer{border-top:1px solid var(--edge);margin-top:12px;padding-top:9px;color:var(--muted);font-size:11px}
.learning{margin-top:12px;padding:12px;background:var(--panel);border:1px solid var(--edge);border-radius:9px}
.learning-grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,295px),1fr));gap:10px;margin-top:9px}
.learning-card{padding:10px;border:1px solid var(--edge);border-radius:7px;background:#0d1521}
.learning-card h3{font-size:13px;color:#c4d9ec;margin:0 0 7px}.learning-card p{font-size:12px;color:var(--muted);margin:0 0 7px}
.learning-card strong{color:var(--text);font-weight:600}.learning a{color:#a8d4f3}
.price-toggle{display:inline-flex;align-items:center;gap:6px;margin-top:6px;color:#e9cf8f;font-size:11px;cursor:pointer}
.price-toggle input{accent-color:#e9bf64}
footer p{margin:0 0 4px}footer strong{color:#c9d7e5;font-weight:500}.js-plotly-plot .plotly .modebar{right:4px;top:1px}
.js-plotly-plot .plotly .modebar-btn{font-size:11px}.error{color:#ffc4a4;padding:10px}
@media(max-width:780px){
.price-chart,.state-chart{padding-top:26px}
.price-chart .plotly .modebar,.state-chart .plotly .modebar{transform:translateY(-26px)}
}
@media(min-width:1700px){main{max-width:1600px}}@media(max-width:780px){main{padding:15px 12px}header{display:block}.badge{display:inline-block;margin-top:8px}.grid{grid-template-columns:1fr}.wide{grid-column:auto}.chart{height:250px}.price-chart{height:276px}.state-chart{height:366px}.heatmap-chart{height:340px}.volume-chart{height:220px}.readout{gap:8px 16px}.controls .hint{display:block;width:100%;margin-left:0}}
"""


def render_dashboard(metrics, target, benchmark, ytd_return, output_path, snapshot_path=None, generated_at=None, *, synthetic=False, embed_plotly=True):
    """Persist a generation timestamp per identical metrics + renderer + package version.

    Replaying the same snapshot reuses its generation time, so HTML remains byte-identical.
    It does not falsely label cached prices as a fresh download.
    """
    from plotly import __version__ as plotly_version
    charts = build_charts(metrics, target, benchmark)
    payload = metrics.to_csv(float_format="%.17g").encode()
    fingerprint = hashlib.sha256(payload + Path(__file__).read_bytes() +
                  json.dumps([target,benchmark,float(ytd_return),plotly_version,synthetic,embed_plotly]).encode()).hexdigest()
    output_path = Path(output_path)
    snapshot_path = Path(snapshot_path) if snapshot_path else output_path.with_suffix(".snapshot.json")
    previous = json.loads(snapshot_path.read_text(encoding="utf-8")) if snapshot_path.exists() else {}
    if previous.get("fingerprint") == fingerprint:
        stamp = previous["generated_at_utc"]
    else:
        stamp = (generated_at or datetime.now(timezone.utc)).astimezone(timezone.utc).isoformat()
    local = datetime.fromisoformat(stamp).astimezone(ZoneInfo("America/Los_Angeles"))
    latest = metrics.iloc[-1]
    if not np.isclose(float(ytd_return),float(latest.Price_Index/100-1),rtol=1e-10,atol=1e-12):
        raise ValueError("Header YTD return must match the latest dated metric observation.")
    last_date = metrics.index[-1].strftime("%d %b %Y")
    first_date = metrics.index[0].strftime("%Y-%m-%d")
    last_iso = metrics.index[-1].strftime("%Y-%m-%d")
    # Plain copies of the time series let the date buttons rescale each vertical axis
    # without reading Plotly's internal (typed-array) trace storage.
    series = {"dates": list(metrics.index.strftime("%Y-%m-%d"))}
    for key, column in [("price", "Price_Index"), ("volatility", "Realized_Vol"),
                        ("distance", "Dispersion_Proxy"), ("volume", "Rolling_Volume")]:
        series[key] = [None if pd.isna(v) else float(v) * (10000 if key == "distance" else 1) for v in metrics[column]]
    series["benchmark_price"] = [float(v) for v in metrics.Benchmark_Price_Index]
    series["ideal_price"] = [float(v) for v in metrics.Ideal_3x_Index]
    panels = []
    words = {"target": target, "benchmark": benchmark, "base_year": metrics.index[0].year - 1}
    included = metrics["Disp_Bucket"].notna() & metrics["Vol_Bucket"].notna()
    column_counts = metrics.loc[included, "Disp_Bucket"].value_counts().reindex(["Very Low", "Low", "Medium", "High"], fill_value=0)
    column_shares = " · ".join(f"{name} {count / included.sum():.0%}" for name, count in column_counts.items()) if included.any() else ""
    first_included = metrics.index[included.to_numpy()].min().strftime("%d %b %Y") if included.any() else ""
    trail_start = metrics.index[-20:][0].strftime("%d %b")
    heatmap_note = (f'<p class="note">Included: {included.sum()} of {len(metrics)} days ({first_included} to {last_date}); '
                    f'{(~included).sum()} days without 20 earlier observations this year are excluded. '
                    'Volatility bands: Low up to and including 40%; Medium above 40% to 70%; High above 70% to 100%; Very High above 100%.</p>'
                    '<p class="note">Distance bands use quartile cutoffs from earlier days this year, so columns need not hold 25% of days each '
                    f'(here {escape(column_shares)}). “High” means relatively weaker alignment for this pair.</p>')
    if not included.any():
        heatmap_note = ('<p class="note">No calibrated observations yet. The heatmap will populate '
                        'once an observation has at least 20 earlier observations in the current year.</p>')
    recent_start = metrics.iloc[-min(20,len(metrics))]
    state_note = (f'<p class="note"><strong>Latest ({metrics.index[-1].strftime("%d %b")}):</strong> '
                  f'{latest.Realized_Vol:.1%} volatility · {latest.Dispersion_Proxy * 10000:.2f} bp distance '
                  f'(correlation {latest.Correlation_vs_QQQ:.4%}). '
                  f'At the start of the recent window ({trail_start}): {recent_start.Realized_Vol:.1%} · '
                  f'{recent_start.Dispersion_Proxy * 10000:.2f} bp.</p>'
                  '<p class="note">Gray dots = earlier this year; blue-to-teal dots = recent sessions, with brighter teal for newer dates. '
                  'The white diamond is the latest. Hover for exact dates and values. '
                  'A sharp shift can occur when a large return enters or leaves the rolling window; no path between observations is assumed.</p>'
                  '<p class="note">Small distances still mean very close correlation; this is not leverage tracking error.</p>')
    for key in ["price", "volatility", "distance", "heatmap", "state", "volume"]:
        title, caption = CAPTIONS[key]
        title, caption = title.format(**words), caption.format(**words)
        if synthetic:
            caption = caption.replace("trading days", "simulated weekdays").replace("shares traded", "simulated shares traded")
        if synthetic and key == "price":
            title = "Normalized synthetic price"
            caption = (f"Fictional {target} and {benchmark} paths each start at 100 at their prior-year anchor. "
                       "150 means a simulated 50% gain. The daily-reset comparison illustrates compounding, not real fund performance.")
        chart_config = {**CONFIG, "displayModeBar": False} if key == "heatmap" else CONFIG
        chart = charts[key].to_html(full_html=False, include_plotlyjs=False,
                                    div_id="atlas-"+key, config=chart_config, default_width="100%", default_height="100%")
        # Plotly's inline chart element takes the exact height of this enclosing card region.
        note = state_note if key == "state" else heatmap_note if key == "heatmap" else ''
        klass = "card wide" if key in ("price","volume") else "card"
        chartklass = "chart "+("state-chart" if key == "state" else "heatmap-chart" if key == "heatmap" else "volume-chart" if key == "volume" else "price-chart" if key == "price" else "")
        toggle = ('<label class="price-toggle"><input type="checkbox" id="ideal-toggle"> '
                  f'Show theoretical daily-compounded 3x {escape(benchmark)} (frictionless proxy, not official index/NAV)</label>') if key == "price" else ""
        panels.append(f'<section class="{klass}" aria-labelledby="heading-{key}"><h2 id="heading-{key}">{escape(title)}</h2>'
                      f'<p class="caption">{escape(caption)}</p>{toggle}<div class="{chartklass}">{chart}</div>{note}</section>')
    # Use the calculated zone so the header cannot drift from classify_zone.
    zone = str(latest.get("Zone", ""))
    state_text = ("Uncalibrated (needs 20 earlier observations this year)" if zone == "Uncalibrated"
                  else zone.replace(" / ", " · "))
    date_text = local.strftime("%d %b %Y, %I:%M %p %Z")
    plotly_script = ("<script>" + get_plotlyjs() + "</script>" if embed_plotly else
                     '<script src="https://cdn.plot.ly/plotly-3.1.0.min.js"></script>')
    badge = "SYNTHETIC DEMO - fictional data" if synthetic else "Daily-data snapshot - Updated manually"
    demo_notice = ('<p class="caption" style="margin:8px 0;color:#f0c36a">All prices, volumes and dates are simulated. '
                   'SIM-3X and SIM-1X are fictional instruments, not TQQQ or QQQ. Illustrative weekdays are not exchange sessions. '
                   'PUBLIC PREVIEW: the QQQ / TQQQ version is maintained locally while market-data publication permissions are being reviewed.</p>' if synthetic else '')
    data_note = ("Seeded synthetic prices and volumes; no market data or account information. "
                 "Illustrative calendar and scenarios; not live or historical market observations." if synthetic else
                 "Yahoo Finance via yfinance. Daily adjusted prices and trading volume; not real-time quotes. Updates only when regenerated.")
    observation_label = "Latest simulated date" if synthetic else "Latest market observation"
    return_label = "YTD simulated return" if synthetic else "YTD adjusted return"
    page = f'''<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>Atlas Observatory | {escape(target)} / {escape(benchmark)}</title><style>{CSS}</style>
{plotly_script}</head><body><main>
<header><div><h1>Atlas Observatory</h1><p class="sub">{escape(target)} monitoring · {escape(benchmark)} is the return-alignment benchmark</p></div>
<span class="badge">{badge}</span></header>{demo_notice}
<details class="origin"><summary>From self-study research to Atlas</summary>
<p>Atlas grew out of V&amp;D Cloud, a self-study project exploring whether volatility and cross-sectional dispersion could support an Ichimoku-inspired market-regime framework. The research produced descriptive structure but did not establish predictive validity.</p>
<p>Atlas carries that learning into a simpler monitoring dashboard: {escape(target)} is the instrument being observed, and {escape(benchmark)} is its return-alignment benchmark. Its pairwise correlation-distance measure differs from the country/stock cross-sectional dispersion used in the research.</p>
<p><a href="https://github.com/MJNolan37/vd-cloud#research-question-and-motivation">Read the research story and methodology</a> · <a href="https://github.com/MJNolan37/vd-cloud#verified-revised-results">Explore the research findings</a></p></details>
<div class="readout"><div><span>Latest observation</span><strong>{last_date}</strong></div>
<div><span>{return_label}</span><strong>{ytd_return:.1%}</strong></div>
<div><span>20-day annualized volatility</span><strong>{latest.Realized_Vol:.1%}</strong></div>
<div><span>20-day correlation with {escape(benchmark)}</span><strong>{latest.Correlation_vs_QQQ:.4%}</strong></div>
<div><span>Descriptive state</span><strong>{escape(state_text)}</strong></div></div>
<p class="note state-rule">State rule: volatility of 80% or more is high; correlation distance at or above the 75th percentile of earlier days this year is high using the same percentile value as the heatmap. The heatmap’s volatility bands are separate; its distance bands put exact cutoff ties in the lower band.</p>
<nav class="controls" aria-label="Chart views"><button class="active" data-range="all">Year to date</button>
<button data-range="90">Last 90 days</button><button data-range="30">Last 30 days</button>
<button id="reset-view">Reset all charts</button><span class="hint">Use + / − within a chart to zoom. Date buttons set the range of the four time-series charts and rescale their vertical axes; the heatmap and state chart always cover the year to date.</span></nav>
<div class="grid">{''.join(panels)}</div>
{learning_html(metrics,target,benchmark,synthetic=synthetic)}
<footer><p><strong>Data:</strong> {escape(data_note)}</p>
<p>{observation_label}: <strong>{last_date}</strong> · Dashboard generated: <strong>{escape(date_text)} · America/Los_Angeles</strong></p>
<p>{("Simulated examples are instructional only." if synthetic else "Historical data may be revised.")} Metrics and state labels are descriptive research, not validated forecasts or trading recommendations.</p></footer>
</main><script>
const timeCharts = ['price','volatility','distance','volume'];
const allCharts = ['price','volatility','distance','heatmap','state','volume'];
const lastDate = {json.dumps(last_iso)}, firstDate = {json.dumps(first_date)};
const series = {json.dumps(series)};
let selectedStart = firstDate;
function priceRange(start, end) {{
 const columns = ['price','benchmark_price'];
 if(document.getElementById('ideal-toggle').checked) columns.push('ideal_price');
 const ys = columns.flatMap(key => series.dates.map((x,i)=>[x,series[key][i]]).filter(([x,y])=>x>=start && x<=end && Number.isFinite(y)).map(([,y])=>y));
 if (!ys.length) return null;
 const lo=Math.min(...ys), hi=Math.max(...ys), pad=(hi-lo || Math.abs(hi) || 1)*0.08;
 return [lo-pad,hi+pad];
}}
document.getElementById('ideal-toggle').addEventListener('change', async (event) => {{
 const gd=document.getElementById('atlas-price');
 await Plotly.restyle(gd, {{visible:event.target.checked}}, [2]);
 const range=gd.layout.xaxis.range;
 const start=range ? String(range[0]).slice(0,10) : selectedStart;
 const end=range ? String(range[1]).slice(0,10) : lastDate;
 const y=priceRange(start,end);
 if(y) Plotly.relayout(gd, {{'yaxis.range':y,'yaxis.autorange':false}});
}});
document.querySelectorAll('[data-range]').forEach(button => button.addEventListener('click', () => {{
 document.querySelectorAll('[data-range]').forEach(b => b.classList.remove('active'));button.classList.add('active');
 const date = new Date(lastDate+'T12:00:00Z');date.setUTCDate(date.getUTCDate()-Number(button.dataset.range));
 const start = button.dataset.range==='all' ? firstDate : date.toISOString().slice(0,10);
 selectedStart=start;
 timeCharts.forEach(key => {{
  const gd = document.getElementById('atlas-'+key);
  const ys = series.dates.map((x,i)=>[x, series[key][i]]).filter(([x,y])=>x>=start && x<=lastDate && Number.isFinite(y)).map(([,y])=>y);
  const update = {{'xaxis.range':[start,lastDate],'xaxis.autorange':false}};
  if (ys.length) {{
   const lo = Math.min(...ys), hi = Math.max(...ys), pad = (hi-lo || Math.abs(hi) || 1)*0.08;
   update['yaxis.range'] = key==='price' ? priceRange(start,lastDate) : [0, hi+pad];
   update['yaxis.autorange'] = false;
  }}
  Plotly.relayout(gd, update);
 }});
}}));
document.getElementById('reset-view').addEventListener('click', () => {{
 selectedStart=firstDate;
 allCharts.forEach(key => Plotly.relayout('atlas-'+key, {{'xaxis.autorange':true,'yaxis.autorange':true}}));
 document.querySelectorAll('[data-range]').forEach(b=>b.classList.toggle('active',b.dataset.range==='all'));
}});
// Plotly needs the intermediate HTML wrapper to have a definite height.
let resizeFrame;
function resizeCharts() {{
 cancelAnimationFrame(resizeFrame);
 resizeFrame = requestAnimationFrame(() => allCharts.forEach(key => {{
   const chart = document.getElementById('atlas-'+key);
   if (chart && chart._fullLayout) Plotly.Plots.resize(chart);
 }}));
}}
window.addEventListener('load', resizeCharts);
window.addEventListener('resize', resizeCharts);
if ('ResizeObserver' in window) {{
 const observer = new ResizeObserver(resizeCharts);
 document.querySelectorAll('.chart').forEach(chart => observer.observe(chart));
}}
</script></body></html>'''
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(page, encoding="utf-8", newline="\n")
    snapshot_path.parent.mkdir(parents=True, exist_ok=True)
    snapshot_path.write_text(json.dumps({"fingerprint":fingerprint,"generated_at_utc":stamp,
        ("latest_simulated_date" if synthetic else "latest_market_observation"):last_iso,"timezone":"America/Los_Angeles",
        "data_mode":"synthetic_demo" if synthetic else "daily_snapshot_manual_refresh"},indent=2)+"\n",encoding="utf-8",newline="\n")
    return charts
