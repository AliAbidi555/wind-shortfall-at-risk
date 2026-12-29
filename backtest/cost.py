"""Cost of buying back the wind shortfall at pool price, as if the forecast had been sold firm."""
import sys
from pathlib import Path
import numpy as np, pandas as pd
sys.path.insert(0, str(Path(__file__).parent))
from curtailment import join

def add_later_prices(d, folder):
    """Fill months after AESO's file ends with prices saved by backtest/poolprice.py."""
    f = Path(folder)/"poolprice.csv"
    if f.exists():
        p = pd.read_csv(f, parse_dates=["utc"]).drop_duplicates("utc", keep="last").set_index("utc").price
        d["price"] = d.price.fillna(d.utc.map(p))
    return d

def summary(g):
    gen = g.ACTUAL.sum()
    cost = g.short*g.price
    day = cost.groupby(g.local.dt.date).sum()
    top = cost.nlargest(int(np.ceil(.01*len(cost)))).sum()/cost.sum()
    return dict(hours=len(g), avg_price=g.price.mean(), price_in_short=cost.sum()/g.short.sum(),
                cost_m=cost.sum()/1e6, net_m=(g.loss*g.price).sum()/1e6, per_mwh_gen=cost.sum()/gen,
                curtailed_mwh_share=100*np.minimum(g.cut, g.short).sum()/g.short.sum() if g.cut.notna().all() else np.nan,
                curtailed_cost_share=100*(np.minimum(g.cut, g.short)*g.price).sum()/cost.sum() if g.cut.notna().all() else np.nan,
                hour_p95=cost.quantile(.95)/1e3, hour_p99=cost.quantile(.99)/1e3,
                day_p95=day.quantile(.95)/1e6, day_p99=day.quantile(.99)/1e6, day_max=day.max()/1e6,
                top1pct=100*top)

def main(archive, folder):
    d, _ = join(archive, folder)
    d = add_later_prices(d, folder)
    d["loss"] = d.OPT-d.ACTUAL
    d["short"] = d.loss.clip(lower=0)
    d = d.sort_values("utc")
    print("hours without a price:", d.price.isna().groupby(d.year).sum().to_dict())
    x = d[d.price.notna()]
    x = x.assign(period=x.year.astype(str))
    print(pd.DataFrame({k: summary(g) for k, g in x.groupby("period")}).round(1).to_string())
    print("Jan-Jul only\n", pd.DataFrame({k: summary(g) for k, g in x[x.local.dt.month <= 7].groupby("period")}).round(1).to_string())
    print("correlation of forecast miss with price:", x.groupby("period").apply(lambda g: g.loss.corr(g.price, method="spearman")).round(2).to_dict())
    c = (x.short*x.price).groupby(x.local.dt.date).sum()
    print("worst days ($m)\n", (c.nlargest(5)/1e6).round(1).to_string())

if __name__ == "__main__": main(sys.argv[1], sys.argv[2])
