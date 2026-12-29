# rolling VaR style backtest on wind shortfall
# python backtest/backtest.py data/archive
import sys
import numpy as np
import pandas as pd
from scipy import stats
from load import load

WINDOW = 365 * 24
GAP = 48   # forecasts are day ahead so leave 2 days out


def kupiec(x, n, p):
    r = x / n
    lr = -2 * (stats.binom.logpmf(x, n, p) - stats.binom.logpmf(x, n, r))
    return stats.chi2.sf(max(0, lr), 1)


def christoffersen(h):
    prev, cur = h[:-1], h[1:]
    n00 = ((prev == 0) & (cur == 0)).sum()
    n01 = ((prev == 0) & (cur == 1)).sum()
    n10 = ((prev == 1) & (cur == 0)).sum()
    n11 = ((prev == 1) & (cur == 1)).sum()
    p = (n01 + n11) / len(cur)
    p0 = n01 / (n00 + n01)
    p1 = n11 / (n10 + n11)

    def ll(k, q):
        return k * np.log(q) if k > 0 else 0

    l0 = ll(n00 + n10, 1 - p) + ll(n01 + n11, p)
    l1 = ll(n00, 1 - p0) + ll(n01, p0) + ll(n10, 1 - p1) + ll(n11, p1)
    return stats.chi2.sf(-2 * (l0 - l1), 1), p1


def block_ci(h, days, block=7, reps=2000):
    # resample whole weeks, hours are way too correlated
    g = pd.DataFrame({"d": days, "h": h}).groupby("d").h.agg(["sum", "count"]).values
    rng = np.random.default_rng(1)
    k = int(np.ceil(len(g) / block))
    starts = rng.integers(0, len(g) - block + 1, (reps, k))
    out = []
    for s in starts:
        idx = (s[:, None] + np.arange(block)).ravel()
        out.append(g[idx, 0].sum() / g[idx, 1].sum())
    return np.percentile(out, [2.5, 97.5])


if __name__ == "__main__":
    df = load(sys.argv[1]).dropna(subset=["utc"]).sort_values("utc").reset_index(drop=True)
    df["loss"] = df.OPT - df.ACTUAL
    df["pct"] = df.loss / df.MCR
    df["year"] = df.local.dt.year

    ok = df.dropna(subset=["OPT", "ACTUAL", "MIN"])
    for y, g in ok.groupby("year"):
        print(y, len(g), "bias", round(g.loss.mean()), "mae", round(g.loss.abs().mean()),
              "p95", round(g.loss.quantile(.95)), "p99", round(g.loss.quantile(.99)),
              "p95 % cap", round(100 * g.pct.quantile(.95), 1),
              "below min %", round(100 * (g.ACTUAL < g.MIN).mean(), 1))

    # refit once a day on the previous year
    pct = df.pct.values
    fcst = (df.OPT / df.MCR).values
    cols = ["hist_95", "hist_99", "normal_95", "normal_99", "cond_95", "cond_99"]
    for c in cols:
        df[c] = np.nan
    df["es_95"] = np.nan
    for i in range(WINDOW + GAP, len(df), 24):
        x = pct[i - GAP - WINDOW:i - GAP]
        f = fcst[i - GAP - WINDOW:i - GAP]
        keep = ~np.isnan(x)
        x, f = x[keep], f[keep]
        rows = df.index[i:i + 24]
        # separate quantile for each decile of the forecast level
        edges = np.quantile(f, np.arange(.1, 1, .1))
        b = np.searchsorted(edges, f)
        today = np.searchsorted(edges, fcst[i:i + 24])
        for p in [.95, .99]:
            n = str(int(p * 100))
            df.loc[rows, "hist_" + n] = np.quantile(x, p)
            df.loc[rows, "normal_" + n] = x.mean() + x.std(ddof=1) * stats.norm.ppf(p)
            q = np.array([np.quantile(x[b == j], p) for j in range(10)])
            df.loc[rows, "cond_" + n] = q[today]
        df.loc[rows, "es_95"] = x[x > np.quantile(x, .95)].mean()

    t = df.dropna(subset=["pct", "hist_95", "MIN"])
    print("\ntest period", t.local.min(), t.local.max(), len(t), "hours")
    for c in cols:
        target = .05 if c.endswith("95") else .01
        hit = (t.pct > t[c]).astype(int).values
        lo, hi = block_ci(hit, t.local.dt.date.values)
        cp, after = christoffersen(hit)
        print(c, "breach %", round(100 * hit.mean(), 2), "target", 100 * target,
              "ci", round(100 * lo, 2), round(100 * hi, 2),
              "kupiec p", round(kupiec(hit.sum(), len(hit), target), 4),
              "christoffersen p", round(cp, 4),
              "breach after breach %", round(100 * after, 1))
        print("   by year", (pd.Series(hit).groupby(t.year.values).mean() * 100).round(1).to_dict())

    print()
    for y, g in t.groupby("year"):
        print(y, "avg VaR95 MW", round((g.hist_95 * g.MCR).mean()), "ES95 MW", round((g.es_95 * g.MCR).mean()))
    print("\nworst hours")
    print(t.nlargest(5, "loss")[["local", "OPT", "MIN", "ACTUAL", "loss"]].to_string(index=False))
    print("\nby forecast level (share of capacity)")
    lvl = pd.cut(t.OPT / t.MCR, [0, .2, .4, .6, .8, 1], include_lowest=True).rename("level")
    out = t.groupby(lvl, observed=True).pct.agg(["count", "mean"])
    out["p95"] = t.groupby(lvl, observed=True).pct.quantile(.95)
    print(out.round(3).to_string())
