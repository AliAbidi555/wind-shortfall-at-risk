# cost of buying back the shortfall at pool price
# python backtest/cost.py data/archive data/curtailment
import os
import sys
import numpy as np
import pandas as pd
from curtailment import join


def add_later_prices(df, folder):
    # poolprice.csv comes from poolprice.py, needs the API key
    f = f"{folder}/poolprice.csv"
    if os.path.exists(f):
        p = pd.read_csv(f, parse_dates=["utc"]).drop_duplicates("utc", keep="last")
        df["price"] = df.price.fillna(df.utc.map(p.set_index("utc").price))
    return df


def table(df):
    out = {}
    for y, g in df.groupby("year"):
        cost = g.short * g.price
        day = cost.groupby(g.local.dt.date).sum()
        cut = np.minimum(g.cut, g.short)
        top = cost.sort_values(ascending=False).head(int(np.ceil(len(cost) * .01)))
        r = {}
        r["hours"] = len(g)
        r["avg_price"] = g.price.mean()
        r["price_in_short"] = cost.sum() / g.short.sum()
        r["cost_m"] = cost.sum() / 1e6
        r["net_m"] = (g.loss * g.price).sum() / 1e6   # surplus hours sold at pool price
        r["per_mwh_gen"] = cost.sum() / g.ACTUAL.sum()
        if g.cut.notna().all():
            r["curtailed_mwh_share"] = 100 * cut.sum() / g.short.sum()
            r["curtailed_cost_share"] = 100 * (cut * g.price).sum() / cost.sum()
        else:
            r["curtailed_mwh_share"] = r["curtailed_cost_share"] = np.nan
        r["hour_p95"] = cost.quantile(.95) / 1000
        r["hour_p99"] = cost.quantile(.99) / 1000
        r["day_p95"] = day.quantile(.95) / 1e6
        r["day_p99"] = day.quantile(.99) / 1e6
        r["day_max"] = day.max() / 1e6
        r["top1pct"] = 100 * top.sum() / cost.sum()
        out[y] = r
    return pd.DataFrame(out).round(1).to_string()


if __name__ == "__main__":
    df, _ = join(sys.argv[1], sys.argv[2])
    df = add_later_prices(df, sys.argv[2])
    df["loss"] = df.OPT - df.ACTUAL
    df["short"] = df.loss.clip(lower=0)
    print("hours without a price:", df.price.isna().groupby(df.year).sum().to_dict())
    df = df[df.price.notna()]

    print(table(df))
    print("Jan-Jul only")
    print(table(df[df.local.dt.month <= 7]))
    print("correlation of forecast miss with price:",
          {str(y): round(float(g.loss.corr(g.price, method="spearman")), 2) for y, g in df.groupby("year")})
    day = (df.short * df.price).groupby(df.local.dt.date).sum() / 1e6
    print("worst days ($m)")
    print(day.sort_values(ascending=False).head().round(1).to_string())
