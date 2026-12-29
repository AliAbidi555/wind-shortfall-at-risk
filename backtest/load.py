import glob
import pandas as pd

def load(folder):
    dfs = []
    for f in sorted(glob.glob(f"{folder}/Wind_Data_*.csv")):
        d = pd.read_csv(f, dtype=str, skipinitialspace=True, encoding="utf-8-sig")
        d.columns = d.columns.str.strip()   # some years have "ACTUAL "
        dfs.append(d)
    df = pd.concat(dfs, ignore_index=True)
    for c in ["MAX", "MIN", "OPT", "MCR", "ACTUAL"]:
        # june 2023 has numbers like "1,238.82"
        df[c] = pd.to_numeric(df[c].str.replace(",", ""), errors="coerce")
    # last line of every file is a row count so these come out NaT
    df["utc"] = pd.to_datetime(df.FORECAST_DATE_GMT, format="mixed", errors="coerce")
    df["local"] = pd.to_datetime(df.FORECAST_DATE_LOCAL, format="mixed", errors="coerce")
    return df
