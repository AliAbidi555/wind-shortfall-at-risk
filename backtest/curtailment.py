# is the shortfall a bad forecast or curtailment?
# python backtest/curtailment.py data/archive data/curtailment
import sys
import numpy as np
import pandas as pd
from load import load
from backtest import WINDOW, GAP


def join(archive, folder):
    df = load(archive).dropna(subset=["utc", "OPT", "MIN", "ACTUAL"])
    df["year"] = df.local.dt.year

    c = pd.read_csv(f"{folder}/Constrained-MW-by-Planning-Area-and-Fuel-Type.csv").drop_duplicates()
    c["utc"] = pd.to_datetime(c["Date (GMT)"], format="mixed")
    wind = c[c["Fuel Type"] == "WIND"].groupby("utc").Constrained_MW.sum()
    df["cut"] = df.utc.map(wind).fillna(0)
    df.loc[df.utc >= "2026-01-01 07:00", "cut"] = np.nan   # file ends dec 2025

    p = pd.read_csv(f"{folder}/Hourly_Metered_Volumes_and_Pool_Price_and_AIL_2020-Jul2025.csv")
    p.columns = p.columns.str.strip()
    price_col = [x for x in p.columns if "PRICE" in x.upper()][0]
    p.index = pd.to_datetime(p.Date_Begin_GMT, format="mixed")
    df["price"] = df.utc.map(p[price_col][~p.index.duplicated()])
    return df, c


def stats(name, y, loss, cap, below):
    print(y, name.ljust(24), "bias", round(loss.mean(), 1), "mae", round(loss.abs().mean(), 1),
          "p95", round(loss.quantile(.95), 1),
          "p95 % cap", round(100 * (loss / cap).quantile(.95), 1),
          "p99 % cap", round(100 * (loss / cap).quantile(.99), 1),
          "below min %", round(100 * below.mean(), 1))


if __name__ == "__main__":
    df, c = join(sys.argv[1], sys.argv[2])
    c["year"] = pd.to_datetime(c["Date (MPT)"], format="mixed").dt.year
    print("constrained GWh")
    print((c.groupby(["year", "Fuel Type"]).Constrained_MW.sum().unstack() / 1000).round(1).to_string())
    print()

    df = df[df.cut.notna()]
    df["loss"] = df.OPT - df.ACTUAL
    df["adj"] = df.loss - df.cut
    for y, g in df.groupby("year"):
        stats("published", y, g.loss, g.MCR, g.ACTUAL < g.MIN)
        stats("curtailed added back", y, g.adj, g.MCR, g.ACTUAL + g.cut < g.MIN)
        # check it isn't just the adjustment: drop curtailed hours completely
        u = g[g.cut == 0]
        stats("uncurtailed hours only", y, u.loss, u.MCR, u.ACTUAL < u.MIN)
        # price of 0 usually means oversupply (prices here stop july 2025)
        q = g[g.price > 0]
        stats("added back, price > 0", y, q.adj, q.MCR, q.ACTUAL + q.cut < q.MIN)

    print()
    # did 2025 really get worse than 2022? resample weeks
    rng = np.random.default_rng(1)
    for col in ["loss", "adj"]:
        boot = {}
        for y in [2022, 2025]:
            g = df[df.year == y]
            x = (100 * g[col] / g.MCR).values
            starts = rng.integers(0, len(x) - 168, (2000, 52))
            boot[y] = np.array([np.quantile(x[(s[:, None] + np.arange(168)).ravel()], .95) for s in starts])
            boot[y, "p95"] = np.quantile(x, .95)
        lo, hi = np.percentile(boot[2025] - boot[2022], [2.5, 97.5])
        print(col, "p95 % cap, 2025 minus 2022:", round(boot[2025, "p95"] - boot[2022, "p95"], 1),
              "ci", round(lo, 1), round(hi, 1))

    # do breaches still cluster with curtailment added back
    pct = (df.sort_values("utc").adj / df.sort_values("utc").MCR).values
    hit = []
    for i in range(WINDOW + GAP, len(pct), 24):
        hit.extend(pct[i:i + 24] > np.quantile(pct[i - GAP - WINDOW:i - GAP], .95))
    hit = np.array(hit)
    print("adj, 365 day limit: breach %", round(100 * hit.mean(), 1),
          "breach after breach %", round(100 * hit[1:][hit[:-1]].mean(), 1))

    print()
    for y, g in df.groupby("year"):
        print(y, "curtailed % of possible wind", round(100 * g.cut.sum() / (g.ACTUAL + g.cut).sum(), 1),
              "| hours curtailed %", round(100 * (g.cut > 0).mean()),
              "| in worst 5% of hours", round(100 * (g[g.loss >= g.loss.quantile(.95)].cut > 0).mean()))

    print("\nworst hours")
    print(df.sort_values("loss", ascending=False).head(8)[["local", "OPT", "ACTUAL", "cut", "loss", "adj"]].to_string(index=False))
