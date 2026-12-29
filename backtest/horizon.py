# the yearly files don't say how far ahead the forecast was made
# compare with the file AESO labels day-ahead (mar 2023 - mar 2025)
import sys
import pandas as pd
from load import load

a = load(sys.argv[1]).dropna(subset=["utc"])
d = pd.read_csv(sys.argv[2], dtype=str)
d["utc"] = pd.to_datetime(d.FORECAST_DATE_GMT, format="mixed", errors="coerce")
for c in ["WIND_OPT", "WIND_ACTUAL", "WIND_MIN"]:
    d[c] = pd.to_numeric(d[c].str.replace(",", ""), errors="coerce")

m = a.merge(d[["utc", "WIND_OPT", "WIND_ACTUAL", "WIND_MIN"]], on="utc").dropna(subset=["OPT", "WIND_OPT"])
print(len(m), "hours matched")
for x in ["OPT", "ACTUAL", "MIN"]:
    diff = (m[x] - m["WIND_" + x]).abs()
    print(x, "same in", round(100 * (diff < .01).mean(), 2), "% of hours, max diff", round(diff.max(), 1))
