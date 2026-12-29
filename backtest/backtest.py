"""Out-of-sample shortfall-at-risk backtest. Window 365 days, 2-day embargo, refit daily."""
import sys
from pathlib import Path
import numpy as np, pandas as pd
from scipy import stats
sys.path.insert(0, str(Path(__file__).parent))
from load import load
W, GAP = 365*24, 48
def kupiec(x, n, p):
    r = x/n
    ll = lambda q: stats.binom.logpmf(x, n, q)
    return stats.chi2.sf(max(0, -2*(ll(p)-ll(r))), 1)
def christoffersen(h):
    a, b = h[:-1], h[1:]
    n = np.array([[np.sum((a==i)&(b==j)) for j in (0,1)] for i in (0,1)])
    p = n[:,1].sum()/n.sum(); q = n[:,1]/n.sum(1)
    xl = lambda k, q: k*np.log(q) if k else 0.0
    l0 = xl(n[:,0].sum(),1-p)+xl(n[:,1].sum(),p)
    l1 = sum(xl(n[i,0],1-q[i])+xl(n[i,1],q[i]) for i in (0,1))
    return stats.chi2.sf(-2*(l0-l1),1), q[1]
def block_ci(h, days, B=2000, block=7, seed=1):
    g = pd.DataFrame(dict(d=days, h=h)).groupby("d").h.agg(["sum","count"]).to_numpy()
    rng = np.random.default_rng(seed); k = int(np.ceil(len(g)/block))
    s = rng.integers(0, len(g)-block+1, (B,k))[:,:,None]+np.arange(block)
    r = g[s.reshape(B,-1)].sum(1)
    return np.percentile(r[:,0]/r[:,1], [2.5,97.5])
def main(folder):
    d = load(folder).dropna(subset=["utc"]).sort_values("utc").reset_index(drop=True)
    d["loss"] = d.OPT-d.ACTUAL
    d["l"], d["f"] = d.loss/d.MCR, d.OPT/d.MCR
    res = {f"{m}_{int(p*100)}": np.full(len(d), np.nan) for m in ("hist","normal","cond") for p in (.95,.99)}
    es = np.full(len(d), np.nan)
    l, f = d.l.to_numpy(), d.f.to_numpy()
    for s in range(W+GAP, len(d), 24):
        a = slice(s-GAP-W, s-GAP); ok = ~np.isnan(l[a]) & ~np.isnan(f[a]); L, F = l[a][ok], f[a][ok]
        t = slice(s, min(s+24, len(d)))
        edges = np.quantile(F, np.arange(.1,1,.1)); b, bt = np.searchsorted(edges,F), np.searchsorted(edges,f[t])
        for p in (.95,.99):
            k = int(p*100); q = np.quantile(L,p)
            res[f"hist_{k}"][t] = q
            res[f"normal_{k}"][t] = L.mean()+L.std(ddof=1)*stats.norm.ppf(p)
            res[f"cond_{k}"][t] = np.array([np.quantile(L[b==j],p) for j in range(10)])[bt]
            if p==.95: es[t] = L[L>q].mean()
    for k,v in res.items(): d[k] = v
    d["es95"] = es
    v = d.dropna(subset=["l","hist_95","MIN"]).copy()
    v["year"] = v.local.dt.year; v["day"] = v.local.dt.date
    print("SUMMARY by year (all valid hours)")
    z = d.dropna(subset=["OPT","ACTUAL","MIN"]); z = z.assign(year=z.local.dt.year)
    for y,g in z.groupby("year"):
        print(y,len(g),"cap",round(g.MCR.mean()),"bias %.0f MAE %.0f biasPct %.2f P95 %.0f P99 %.0f max %.0f P95pct %.1f belowMIN %.1f"%(g.loss.mean(),g.loss.abs().mean(),100*g.l.mean(),g.loss.quantile(.95),g.loss.quantile(.99),g.loss.max(),100*g.l.quantile(.95),100*(g.ACTUAL<g.MIN).mean()))
    print("test",v.local.min(),v.local.max(),len(v))
    rows=[]
    for m in ("hist","normal","cond"):
        for p in (.95,.99):
            k=f"{m}_{int(p*100)}"; hit=(v.l>v[k]).to_numpy().astype(int); ci=block_ci(hit,v.day.to_numpy())
            c,pr=christoffersen(hit)
            rows.append([k,100*hit.mean(),100*(1-p),100*ci[0],100*ci[1],kupiec(hit.sum(),len(hit),1-p),c,100*pr]+[100*g.mean() for _,g in pd.Series(hit,index=v.year.to_numpy()).groupby(level=0)])
    print(pd.DataFrame(rows,columns=["model","breach%","target","ci_lo","ci_hi","kupiec_p","christ_p","P(breach|breach)%"]+sorted(v.year.unique().tolist())).round(3).to_string(index=False))
    for y,g in v.groupby("year"): print(y,"VaR95 MW %.0f ES95 MW %.0f"%((g.hist_95*g.MCR).mean(),(g.es95*g.MCR).mean()))
    print(v.nlargest(5,"loss")[["local","OPT","MIN","ACTUAL","loss"]].to_string())
    b=pd.cut(v.f,[0,.2,.4,.6,.8,1],include_lowest=True); print(v.groupby(b,observed=True).l.agg(["count","mean",lambda s:s.quantile(.95)]).round(3))
    return v
if __name__=="__main__": main(sys.argv[1])
