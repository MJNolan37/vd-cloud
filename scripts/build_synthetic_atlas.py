"""Reproduce the public Atlas from seeded, completely fictional data; no provider access."""
from pathlib import Path
import argparse
import json
from datetime import datetime, timezone
import sys
import numpy as np
import pandas as pd
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from src.vdcloud import classify_zone, prior_quantile_buckets
from src.atlas_preview import render_dashboard

def make_metrics(seed=3152025):
    rng = np.random.default_rng(seed)
    dates = pd.bdate_range("2024-10-01", "2025-12-31")
    t = np.arange(len(dates))
    market_vol = np.select([t<105,t<170,t<235,t<295], [.009,.023,.013,.029], default=.012)
    drift = np.select([t<105,t<170,t<235,t<295], [.0005,-.0003,.0014,-.0002], default=.0007)
    base = rng.normal(drift,market_vol)
    noise = rng.normal(0,np.where((t>170)&(t<285),.004,.0015))
    leveraged = 3*base - .00025 + noise
    assert (1+leveraged>0).all() and (1+3*base>0).all()
    target,benchmark = "SIM-3X","SIM-1X"
    prices = pd.DataFrame({target:100*np.cumprod(1+leveraged),benchmark:100*np.cumprod(1+base)},index=dates)
    volume = pd.DataFrame({target:np.round(35e6+market_vol*2e9+rng.uniform(0,15e6,len(t)))}, index=dates)
    returns = prices.pct_change(fill_method=None)
    year_start=pd.Timestamp("2025-01-01")
    window=20
    annualization=np.sqrt(252)
    # Reuse the actual calculation cells, not the ingest or real-data save cells.
    notebook=json.loads((ROOT/"atlas/atlas_observatory.ipynb").read_text(encoding="utf8"))
    ns=dict(locals(),np=np,pd=pd,datetime=datetime,classify_zone=classify_zone,prior_quantile_buckets=prior_quantile_buckets)
    for cell_id in ("metrics","zones"):
        cell=next(c for c in notebook["cells"] if c.get("id")==cell_id)
        exec(compile("".join(cell["source"]),cell_id,"exec"),ns)
    return ns["metrics"],target,benchmark

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--offline-copy",action="store_true",help="also produce self-contained HTML in ignored data directory")
    args=parser.parse_args()
    m,target,benchmark=make_metrics()
    (ROOT/"results/atlas_observatory").mkdir(parents=True,exist_ok=True)
    m.rename(columns={"Correlation_vs_QQQ":"Correlation_vs_SIM_1X"}).to_csv(ROOT/"results/atlas_observatory/metrics.csv",index_label="simulated_date")
    stamp=datetime(2026,12,27,tzinfo=timezone.utc)
    render_dashboard(m,target,benchmark,float(m.Price_Index.iloc[-1]/100-1),ROOT/"atlas/index.html",
                     snapshot_path=ROOT/"results/atlas_dashboard_snapshot.json",generated_at=stamp,synthetic=True,embed_plotly=False)
    if args.offline_copy:
        render_dashboard(m,target,benchmark,float(m.Price_Index.iloc[-1]/100-1),ROOT/"data/atlas-synthetic-offline.html",
                         snapshot_path=ROOT/"data/synthetic-offline-snapshot.json",generated_at=stamp,synthetic=True)
    print(f"Rendered {len(m)} fictional observations; no market-data download.")
if __name__=="__main__":
    main()
