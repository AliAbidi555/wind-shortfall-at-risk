"""How much of the wind shortfall is transmission curtailment or oversupply, not forecast error?"""
import sys
from pathlib import Path
import numpy as np, pandas as pd
sys.path.insert(0, str(Path(__file__).parent))
from load import load

def join(archive, folder):
    d = load(archive).dropna(subset=["utc", "OPT", "MIN", "ACTUAL"]).copy()
    c = pd.read_csv(Path(folder)/"Constrained-MW-by-Planning-Area-and-Fuel-Type.csv", encoding="utf-8-sig")
    c["utc"] = pd.to_datetime(c["Date (GMT)"], format="mixed")
    c = c.drop_duplicates()
    w = c[c["Fuel Type"] == "WIND"].groupby("utc").Constrained_MW.sum()
    d["cut"] = d.utc.map(w).fillna(0)
    d.loc[d.utc >= "2026-01-01 07:00", "cut"] = np.nan  # the file ends with 2025
    f = Path(folder)/"Hourly_Metered_Volumes_and_Pool_Price_and_AIL_2020-Jul2025.csv"
    cols = pd.read_csv(f, nrows=0, encoding="utf-8-sig").columns
    price = next(x for x in cols if "PRICE" in x.upper())
    p = pd.read_csv(f, usecols=["Date_Begin_GMT", price], encoding="utf-8-sig")
    p["utc"] = pd.to_datetime(p.Date_Begin_GMT, format="mixed")
    d["price"] = d.utc.map(p.drop_duplicates("utc").set_index("utc")[price])
    d["year"] = d.local.dt.year
    return d, c

def row(loss, cap, below):
    return dict(hours=len(loss), bias=loss.mean(), mae=loss.abs().mean(), p95=loss.quantile(.95),
                p95_pct=100*(loss/cap).quantile(.95), p99_pct=100*(loss/cap).quantile(.99), below_min=100*below.mean())

def main(archive, folder):
    d, c = join(archive, folder)
    c["year"] = pd.to_datetime(c["Date (MPT)"], format="mixed").dt.year
    t = c.pivot_table(index="year", columns="Fuel Type", values="Constrained_MW", aggfunc="sum")/1000
    print("AESO constrained GWh by year\n", t.assign(TOTAL=t.sum(axis=1)).round(1).to_string())
    x = d[d.cut.notna()].copy(); x["loss"] = x.OPT-x.ACTUAL; x["adj"] = x.loss-x.cut
    out = []
    for y, g in x.groupby("year"):
        out.append(dict(year=y, case="published", **row(g.loss, g.MCR, g.ACTUAL < g.MIN)))
        out.append(dict(year=y, case="curtailed MW added back", **row(g.adj, g.MCR, g.ACTUAL+g.cut < g.MIN)))
        k = g[g.cut == 0]; out.append(dict(year=y, case="uncurtailed hours only", **row(k.loss, k.MCR, k.ACTUAL < k.MIN)))
        q = g[g.price.notna() & (g.price > 0)]
        if len(q): out.append(dict(year=y, case="added back, price above $0", **row(q.adj, q.MCR, q.ACTUAL+q.cut < q.MIN)))
    print(pd.DataFrame(out).round(1).to_string(index=False))
    for y, g in x.groupby("year"):
        t = g.loss >= g.loss.quantile(.95)
        print(y, "worst 5%% hours: curtailed %.0f%%, share of their shortfall MWh explained %.0f%%; curtailed hours overall %.0f%%; zero-price hours %d, wind loss there %.0f MW" % (
            100*(g[t].cut > 0).mean(), 100*np.minimum(g[t].cut, g[t].loss).sum()/g[t].loss.sum(), 100*(g.cut > 0).mean(), (g.price <= 0).sum(), g.adj[g.price <= 0].mean()))
    print("curtailed share of possible wind output:", (100*x.groupby("year").cut.sum()/(x.ACTUAL+x.cut).groupby(x.year).sum()).round(1).to_dict())
    z = x[x.price.notna()]
    b = pd.cut(z.price, [-1, 0, 20, 50, 100, 1000]); print(z.groupby(["year", b], observed=True).adj.agg(["count", "mean"]).round(0).unstack().to_string())
    print("8 worst hours\n", x.nlargest(8, "loss")[["local", "OPT", "ACTUAL", "cut", "loss", "adj", "price"]].to_string(index=False))
if __name__ == "__main__": main(sys.argv[1], sys.argv[2])
