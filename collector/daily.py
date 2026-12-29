"""Look after the collector: score finished days, trim old files, send a weekly summary and warnings."""
import os, re, shutil, sys, time
from datetime import date, datetime, timedelta
from pathlib import Path
import collect, score

DATA = Path(os.environ.get("DATA_DIR", "/data"))
RETAIN_DAYS = max(30, int(os.environ.get("RETAIN_DAYS") or 730))
MIN_FREE_GB = 5

def trim(data, retain_days):
    """Delete raw day folders older than the limit, counted from the newest saved file, not the computer's clock."""
    newest = [n for n in (score.newest(data, name) for name in collect.FILES) if n]
    if not newest:
        return 0
    cutoff, removed = min(newest).date() - timedelta(days=retain_days), 0
    for name in collect.FILES:
        for folder in sorted((data / "raw" / name).glob("20*")):
            if re.fullmatch(r"\d{4}-\d\d-\d\d", folder.name) and folder.is_dir() and not folder.is_symlink() \
                    and date.fromisoformat(folder.name) < cutoff:
                shutil.rmtree(folder)
                removed += 1
    return removed

def summary(data):
    rows = [r for (n, _), r in sorted(score.load_scores(data).items()) if n == "wind_rpt_shortterm"][-7:]
    got, due = (sum(r[k] for r in rows) for k in ("updates", "expected"))
    size = sum(p.stat().st_size for p in data.rglob("*") if p.is_file()) / 1e6
    text = (f"Past {len(rows)} days: saved {got} of {due} updates ({100 * got / due:.0f}%), "
            f"longest gap {max(r['longest_gap_min'] for r in rows)} min. {size:.0f} MB in total.")
    table = score.combine(rows, "wind_rpt_shortterm")
    if table:
        t = table[-1]
        text += f" Forecasts {t['ahead'][:-1]} hours ahead missed by {t['error']:.0f} MW on average, against {t['naive']:.0f} for no change."
    return text

def once(flag, active, message):
    """Alert when a problem starts, and again only if it clears and comes back."""
    if active and not flag.exists():
        flag.touch()
        collect.alert(message)
    elif not active:
        flag.unlink(missing_ok=True)

def step(data):
    for r in score.score_new_days(data):
        collect.log(f"scored {r['name']} {r['day']}: {r['updates']} of {r['expected']} updates, longest gap {r['longest_gap_min']} min")
        if r["unreadable"] and r["name"].endswith("shortterm"):
            collect.alert(f"{r['unreadable']} saved files could not be read while scoring {r['day']}.")
    (data / "report.txt").write_text(score.report(data) + "\n")
    removed = trim(data, RETAIN_DAYS)
    if removed:
        collect.log(f"deleted {removed} day folders older than {RETAIN_DAYS} days")
    days = sorted({d for _, d in score.load_scores(data)})
    sent = data / "last_summary"
    # The first summary waits for a full week of scored days.
    last = sent.read_text().strip() if sent.exists() else (days[0] if days else "")
    daytime = 16 <= time.gmtime().tm_hour < 24  # 9 AM to 5 PM in Vancouver, so it never buzzes at night
    if daytime and days and date.fromisoformat(days[-1]) >= date.fromisoformat(last or days[-1]) + timedelta(days=7):
        collect.alert(summary(data))
        sent.write_text(days[-1])
    free = shutil.disk_usage(data).free / 1e9
    once(data / "warned_disk", free < MIN_FREE_GB, f"Only {free:.1f} GB free on the server's disk.")
    beat = data / "heartbeat"
    stale = not beat.exists() or time.time() - beat.stat().st_mtime > 3600
    once(data / "warned_collector", stale, "The collector has stopped running. Check: docker logs wind-collector")

def main():
    collect.log(f"daily job started, keeping {RETAIN_DAYS} days of raw files")
    time.sleep(180)  # let the collector finish its first round after a restart
    while True:
        try:
            step(DATA)
            (DATA / "warned_daily").unlink(missing_ok=True)
        except Exception as e:
            collect.log(f"daily job failed: {e!r}")
            once(DATA / "warned_daily", True, f"The daily job failed: {e!r}")
        (DATA / "heartbeat_daily").touch()
        time.sleep(1800)

if __name__ == "__main__":
    main()
