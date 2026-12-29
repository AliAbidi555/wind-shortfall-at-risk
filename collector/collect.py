"""Save every AESO wind and solar forecast file exactly as published."""
import gzip, hashlib, os, time, urllib.error, urllib.request
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from pathlib import Path

BASE = os.environ.get("BASE_URL", "http://ets.aeso.ca/Market/Reports/Manual/"
                      "Operations/prodweb_reports/wind_solar_forecast")
FILES = ["wind_rpt_shortterm", "wind_rpt_longterm",
         "solar_rpt_shortterm", "solar_rpt_longterm"]
DATA = Path(os.environ.get("DATA_DIR", "/data"))
POLL = int(os.environ.get("POLL_SECONDS", "180"))
NTFY = os.environ.get("NTFY_URL", "")
# Alert when a file has had no new version for this many minutes.
LIMIT = {"shortterm": 60, "longterm": 180}

def log(msg):
    print(f"{datetime.now(timezone.utc):%Y-%m-%d %H:%M:%SZ} {msg}", flush=True)

def alert(msg):
    log("ALERT " + msg)
    if NTFY:
        try:
            req = urllib.request.Request(NTFY, msg.encode(), {"Title": "Wind collector"})
            urllib.request.urlopen(req, timeout=20).close()
        except Exception as e:
            log(f"ntfy failed: {e}")

def fetch(name, since):
    """Return the Last-Modified text if there is a new version, else None."""
    headers = {"User-Agent": "wind-forecast-archive/0.1"}
    if since:
        headers["If-Modified-Since"] = since
    req = urllib.request.Request(f"{BASE}/{name}.csv", headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            body, modified = r.read(), r.headers["Last-Modified"]
    except urllib.error.HTTPError as e:
        if e.code == 304:
            return None
        raise
    if not body.startswith(b"Forecast Transaction Date,") or body.count(b"\n") < 20:
        raise ValueError("unexpected file contents")
    issued = parsedate_to_datetime(modified).astimezone(timezone.utc)
    digest = hashlib.sha256(body).hexdigest()[:8]
    folder = DATA / "raw" / name / f"{issued:%Y-%m-%d}"
    path = folder / f"{issued:%Y%m%dT%H%M%SZ}_{digest}.csv.gz"
    if path.exists():
        return modified
    folder.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    with open(tmp, "wb") as f:
        f.write(gzip.compress(body, mtime=0))
        f.flush()
        os.fsync(f.fileno())
    tmp.rename(path)
    with open(DATA / "fetches.csv", "a") as f:
        f.write(f"{datetime.now(timezone.utc):%Y-%m-%dT%H:%M:%SZ},"
                f"{issued:%Y-%m-%dT%H:%M:%SZ},{name},{digest}\n")
    log(f"saved {name} published {issued:%H:%M}Z")
    return modified

def main():
    seen, last_new, down = {}, {n: time.time() for n in FILES}, set()
    log("started")
    while True:
        for name in FILES:
            try:
                modified = fetch(name, seen.get(name))
                if modified and modified != seen.get(name):
                    seen[name], last_new[name] = modified, time.time()
                    if name in down:
                        down.discard(name)
                        alert(f"{name} is updating again.")
            except Exception as e:
                log(f"{name}: {e}")
            limit = LIMIT[name.rsplit("_", 1)[1]]
            if name not in down and time.time() - last_new[name] > limit * 60:
                down.add(name)
                alert(f"No new {name} for {limit} minutes.")
        (DATA / "heartbeat").touch()
        time.sleep(POLL)

if __name__ == "__main__":
    main()
