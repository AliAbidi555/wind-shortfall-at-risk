import csv, sys
from pathlib import Path
import pandas as pd
def load(folder):
    out=[]
    for p in sorted(Path(folder).glob("Wind_Data_*.csv")):
        d=pd.read_csv(p,skipinitialspace=True,encoding="utf-8-sig",dtype=str)
        d.columns=[c.strip() for c in d.columns]
        d["file"]=p.name; d["line"]=range(2,len(d)+2); out.append(d)
    d=pd.concat(out,ignore_index=True)
    for c in ["MAX","MIN","OPT","MCR","ACTUAL"]: d[c]=pd.to_numeric(d[c].str.replace(",",""),errors="coerce")
    d["utc"]=pd.to_datetime(d["FORECAST_DATE_GMT"],errors="coerce",format="mixed")
    d["local"]=pd.to_datetime(d["FORECAST_DATE_LOCAL"],errors="coerce",format="mixed")
    return d
