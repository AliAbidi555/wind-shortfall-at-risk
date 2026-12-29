"""Score AESO's saved forecasts by how many hours ahead they were made. Standard library only."""
import csv, gzip, io, os, sys
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from pathlib import Path

DATA = Path(os.environ.get("DATA_DIR", "/data"))
# Alberta stopped changing its clocks in 2026 and stays on UTC-6. The collector started after that.
LOCAL = timezone(timedelta(hours=-6))
BINS = {"shortterm": list(range(13)),
        "longterm": [0, 6, 12, 24, 48, 72, 120, 168]}

def number(text):
    try:
        return float(text.replace(",", ""))
    except ValueError:
        return None

def read(path):
    """Return (published time, rows); rows are (target time, min, most likely, max, actual)."""
    issued = datetime.strptime(path.name[:16], "%Y%m%dT%H%M%SZ").replace(tzinfo=timezone.utc)
    text = gzip.decompress(path.read_bytes()).decode("utf-8-sig")
    rows = []
    for r in csv.DictReader(io.StringIO(text)):
        target = datetime.strptime(r["Forecast Transaction Date"], "%Y-%m-%d %H:%M").replace(tzinfo=LOCAL)
        rows.append((target, *(number(r[k] or "") for k in ("Min", "Most Likely", "Max", "Actual"))))
    past = [t for t, *_, a in rows if a is not None]
    if past and not timedelta(0) <= issued - max(past) <= timedelta(hours=4):
        raise ValueError(f"{path.name}: actuals end at {max(past)}, published {issued}. Check the time zone.")
    return issued, rows

def quantile(values, q):
    values = sorted(values)
    i = q * (len(values) - 1)
    lo = int(i)
    return values[lo] + (values[min(lo + 1, len(values) - 1)] - values[lo]) * (i - lo)

def score(name, data=None):
    files, problems, actual = [], [], {}
    for path in sorted(((data or DATA) / "raw" / name).rglob("*.csv.gz")):
        try:
            issued, rows = read(path)
        except (ValueError, KeyError, OSError, EOFError) as e:
            problems.append(str(e))
            continue
        files.append((issued, rows))
        actual.update({t: a for t, *_, a in rows if a is not None})  # latest version wins
    kind = name.rsplit("_", 1)[1]
    edges, groups, used = BINS[kind], defaultdict(list), set()
    for issued, rows in files:
        # The 7-day file is republished within the hour, so score one version an hour.
        slot = issued.replace(minute=0, second=0) if kind == "longterm" else issued
        if slot in used:
            continue
        used.add(slot)
        known = [(t, a) for t, *_, a in rows if a is not None]
        if not known:
            continue
        now = max(known)[1]  # naive forecast: no change from the last actual
        for t, low, likely, high, _ in rows:
            ahead = (t - issued).total_seconds() / 3600
            if likely is None or t not in actual or not edges[0] <= ahead < edges[-1]:
                continue
            b = max(i for i, e in enumerate(edges) if e <= ahead)
            groups[b].append((likely - actual[t], now - actual[t],
                              low is not None and actual[t] < low, t))
    table = []
    for b in sorted(groups):
        g = groups[b]
        mae = sum(abs(e) for e, *_ in g) / len(g)
        naive = sum(abs(n) for _, n, *_ in g) / len(g)
        table.append(dict(ahead=f"{edges[b]}-{edges[b+1]}h", scores=len(g), targets=len({t for *_, t in g}),
                          mae=mae, naive=naive, skill=100 * (1 - mae / naive) if naive else float("nan"),
                          bias=sum(e for e, *_ in g) / len(g), p95_short=quantile([e for e, *_ in g], .95),
                          below_min=100 * sum(x for *_, x, _ in g) / len(g)))
    return files, problems, table

def main(data=None):
    for name in ("wind_rpt_shortterm", "wind_rpt_longterm"):
        files, problems, table = score(name, data)
        print(f"\n{name}: {len(files)} files")
        for p in problems[:5]:
            print("  PROBLEM", p)
        if not files:
            continue
        times = [i for i, _ in files]
        gaps = [(b - a, a) for a, b in zip(times, times[1:])]
        limit = timedelta(minutes=30 if name.endswith("shortterm") else 90)
        big = [g for g in gaps if g[0] > limit]
        print(f"  {times[0]:%Y-%m-%d %H:%M}Z to {times[-1]:%Y-%m-%d %H:%M}Z, gaps over {limit}: {len(big)}"
              + (f", longest {max(big)[0]} from {max(big)[1]:%Y-%m-%d %H:%M}Z" if big else ""))
        if not table:
            print("  nothing to score yet")
            continue
        print("  ahead      scores targets  error  naive  skill%   bias  short95  below_min%")
        for r in table:
            print(f"  {r['ahead']:<9}{r['scores']:>8}{r['targets']:>8}{r['mae']:>7.0f}{r['naive']:>7.0f}"
                  f"{r['skill']:>8.0f}{r['bias']:>7.0f}{r['p95_short']:>9.0f}{r['below_min']:>10.1f}")
    print("\nMW. error: average miss. naive: average miss if output stayed at its last known value."
          "\nskill: improvement over naive. bias: positive means too high. short95: shortfall exceeded in 5% of scores."
          "\nScores close in time are not independent, so judge by days covered, not by the number of scores.")

if __name__ == "__main__":
    main(Path(sys.argv[1]) if len(sys.argv) > 1 else None)
