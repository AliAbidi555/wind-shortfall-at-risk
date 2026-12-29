"""Score AESO's saved wind forecasts by hours ahead, one Alberta day at a time.

daily.py runs this by itself. Run "python /app/score.py" to print the results so far.
Each day becomes one line per file type in scores.jsonl, which is kept after raw files are deleted.
"""
import csv, gzip, io, json, os, sys
from collections import Counter, defaultdict
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

DATA = Path(os.environ.get("DATA_DIR", "/data"))
# Alberta stopped changing its clocks in 2026 and stays on UTC-6. The collector started after that.
LOCAL = timezone(timedelta(hours=-6))
BINS = {"wind_rpt_shortterm": list(range(13)),
        "wind_rpt_longterm": [0, 6, 12, 24, 48, 72, 120, 168]}
BUCKET = 10  # MW, width of the error histogram used for the 95% figure

def number(text):
    try:
        return float(text.replace(",", ""))
    except ValueError:
        return None

def published(path):
    return datetime.strptime(path.name[:16], "%Y%m%dT%H%M%SZ").replace(tzinfo=timezone.utc)

def read(path):
    """Return rows of (target time, min, most likely, max, actual)."""
    issued, rows = published(path), []
    text = gzip.decompress(path.read_bytes()).decode("utf-8-sig")
    for r in csv.DictReader(io.StringIO(text)):
        target = datetime.strptime(r["Forecast Transaction Date"], "%Y-%m-%d %H:%M").replace(tzinfo=LOCAL)
        rows.append((target, *(number(r[k] or "") for k in ("Min", "Most Likely", "Max", "Actual"))))
    past = [t for t, *_, a in rows if a is not None]
    if past and not timedelta(0) <= issued - max(past) <= timedelta(hours=4):
        raise ValueError(f"{path.name}: actuals end at {max(past)}. Check the time zone.")
    return rows

def files_between(data, name, start, end):
    """Files published in [start, end), oldest first."""
    out, day = [], start.astimezone(timezone.utc).date()
    while day <= end.astimezone(timezone.utc).date():
        out += (data / "raw" / name / f"{day}").glob("*.csv.gz")
        day += timedelta(days=1)
    return sorted((p for p in out if start <= published(p) < end), key=lambda p: p.name)

def score_day(name, day, data):
    start = datetime(day.year, day.month, day.day, tzinfo=LOCAL)
    end, edges = start + timedelta(days=1), BINS[name]
    forecasts, actual, bad = [], {}, 0
    for path in files_between(data, name, start - timedelta(hours=edges[-1]), end + timedelta(days=2)):
        try:
            rows = read(path)
        except (ValueError, KeyError, AttributeError, OSError, EOFError) as e:
            print("PROBLEM", path.name, e, flush=True)
            bad += 1
            continue
        known = [(t, a) for t, *_, a in rows if a is not None]
        mine = [r for r in rows if start <= r[0] < end]
        actual.update({r[0]: r[4] for r in mine if r[4] is not None})  # latest version wins
        if known and mine and published(path) < end:
            forecasts.append((published(path), max(known)[1], mine))
    bins, used = {}, set()
    hits = defaultdict(set)
    for issued, now, rows in forecasts:
        # The 7-day file is republished within the hour, so score one version an hour.
        slot = issued.replace(minute=0, second=0) if name.endswith("longterm") else issued
        if slot in used:
            continue
        used.add(slot)
        for t, low, likely, _, _ in rows:
            ahead = (t - issued).total_seconds() / 3600
            if likely is None or t not in actual or not edges[0] <= ahead < edges[-1]:
                continue
            edge = max(e for e in edges if e <= ahead)
            b = bins.setdefault(str(edge), dict(n=0, error=0.0, naive=0.0, bias=0.0, below=0, hist=Counter()))
            miss = likely - actual[t]
            b["n"] += 1
            b["error"] += abs(miss)
            b["naive"] += abs(now - actual[t])  # naive: no change from the last known output
            b["bias"] += miss
            b["below"] += low is not None and actual[t] < low
            b["hist"][str(int(miss // BUCKET))] += 1
            hits[str(edge)].add(t)
    for k, b in bins.items():
        b["targets"] = len(hits[k])
        for x in ("error", "naive", "bias"):
            b[x] = round(b[x], 1)
    times = [published(p) for p in files_between(data, name, start, end)]
    since = max(start, oldest(data, name) or start)  # the first day only counts from the first file
    slots = {t.replace(minute=t.minute // 10 * 10, second=0) for t in times}
    edge_times = [since, *times, end]
    gap = max(b - a for a, b in zip(edge_times, edge_times[1:]))
    return dict(day=str(day), name=name, updates=len(slots),
                expected=round((end - since).total_seconds() / 600), longest_gap_min=round(gap.total_seconds() / 60),
                unreadable=bad, bins=bins)

def load_scores(data):
    path, out = data / "scores.jsonl", {}
    if path.exists():
        for line in path.read_text().splitlines():
            try:
                r = json.loads(line)
                out[r["name"], r["day"]] = r
            except (ValueError, KeyError):
                pass  # a half-written line after a power cut is simply redone
    return out

def newest(data, name):
    folders = sorted(p for p in (data / "raw" / name).glob("20*") if any(p.glob("*.csv.gz")))
    return max(published(p) for p in folders[-1].glob("*.csv.gz")) if folders else None

def oldest(data, name):
    folders = sorted(p for p in (data / "raw" / name).glob("20*") if any(p.glob("*.csv.gz")))
    return min(published(p) for p in folders[0].glob("*.csv.gz")) if folders else None

def score_new_days(data):
    """Score every finished day that has no score yet. Catches up by itself after an outage."""
    done, added = load_scores(data), []
    for name in BINS:
        first, last = oldest(data, name), newest(data, name)
        if not first:
            continue
        day = first.astimezone(LOCAL).date()
        # Three hours of slack lets the last actuals arrive.
        while datetime(day.year, day.month, day.day, tzinfo=LOCAL) + timedelta(days=1, hours=3) <= last:
            if (name, str(day)) not in done:
                r = score_day(name, day, data)
                with open(data / "scores.jsonl", "a") as f:
                    f.write(json.dumps(r) + "\n")
                added.append(r)
            day += timedelta(days=1)
    return added

def combine(rows, name):
    """Add up daily lines into one table."""
    edges, table = BINS[name], []
    for lo, hi in zip(edges, edges[1:]):
        bs = [r["bins"][str(lo)] for r in rows if str(lo) in r["bins"]]
        n = sum(b["n"] for b in bs)
        if not n:
            continue
        hist = Counter()
        for b in bs:
            hist.update({int(k): v for k, v in b["hist"].items()})
        seen = 0
        for k in sorted(hist):
            seen += hist[k]
            if seen >= .95 * n:
                break
        error, naive = (sum(b[x] for b in bs) / n for x in ("error", "naive"))
        table.append(dict(ahead=f"{lo}-{hi}h", n=n, days=len(bs), targets=sum(b["targets"] for b in bs),
                          error=error, naive=naive, skill=100 * (1 - error / naive) if naive else float("nan"),
                          bias=sum(b["bias"] for b in bs) / n, short95=(k + 1) * BUCKET,
                          below=100 * sum(b["below"] for b in bs) / n))
    return table

def report(data):
    scores, lines = load_scores(data), []
    for name in BINS:
        rows = [r for (n, _), r in sorted(scores.items()) if n == name]
        lines.append(f"\n{name}: {len(rows)} days scored")
        if not rows:
            lines.append("  the first day is scored about 3 hours after it ends in Alberta")
            continue
        worst = max(rows, key=lambda r: r["longest_gap_min"])
        lines.append(f"  {rows[0]['day']} to {rows[-1]['day']}, longest gap {worst['longest_gap_min']} min on {worst['day']}")
        lines.append("  ahead     days   scores  error  naive  skill%   bias  short95  below_min%")
        for r in combine(rows, name):
            lines.append(f"  {r['ahead']:<9}{r['days']:>5}{r['n']:>9}{r['error']:>7.0f}{r['naive']:>7.0f}"
                         f"{r['skill']:>8.0f}{r['bias']:>7.0f}{r['short95']:>9.0f}{r['below']:>10.1f}")
    lines.append("\nMW. error: average miss. naive: average miss if output stayed at its last known value."
                 "\nskill: improvement over naive. bias: positive means too high. short95: shortfall exceeded in"
                 "\nabout 5% of scores. Nearby scores are not independent, so judge by days, not scores.")
    return "\n".join(lines)

if __name__ == "__main__":
    print(report(Path(sys.argv[1]) if len(sys.argv) > 1 else DATA))
