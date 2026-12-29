"""Is the yearly archive the same forecast as AESO's published day-ahead file?"""
import sys, numpy as np, pandas as pd
from pathlib import Path
sys.path.insert(0,str(Path(__file__).parent))
from load import load
a=load(sys.argv[1]).dropna(subset=["utc"])
d=pd.read_csv(sys.argv[2],encoding="utf-8-sig",dtype=str); d.columns=[c.strip() for c in d.columns]
for c in d.columns[1:]: d[c]=pd.to_numeric(d[c].str.replace(",",""),errors="coerce")
d["local"]=pd.to_datetime(d.iloc[:,0],errors="coerce",format="mixed")
print(d.columns.tolist(),len(d),d.local.min(),d.local.max(),"dups",d.local.duplicated().sum())
o=[c for c in d.columns if c.endswith("OPT")][0]; ac=[c for c in d.columns if c.endswith("ACTUAL")][0]; mn=[c for c in d.columns if c.endswith("MIN")][0]
k=lambda x:x[~x.local.duplicated(keep=False)&x.local.notna()]
m=k(a).merge(k(d)[["local",o,ac,mn]],on="local").dropna(subset=["OPT",o,"ACTUAL",ac])
print("matched",len(m))
for x,y in(("OPT",o),("ACTUAL",ac),("MIN",mn)):
    e=(m[x]-m[y]).abs(); print(x,"identical(<0.01) %.1f%%"%(100*(e<.01).mean()),"mean abs diff %.1f max %.1f"%(e.mean(),e.max()))
print("MAE archive %.1f  day-ahead %.1f"%((m.OPT-m.ACTUAL).abs().mean(),(m[o]-m[ac]).abs().mean()))
print((m.assign(same=(m.OPT-m[o]).abs()<.01).groupby(m.local.dt.to_period("Q")).same.mean()*100).round(1).to_string())
