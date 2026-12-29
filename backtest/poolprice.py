"""Save hourly Alberta pool prices from AESO's API. Needs AESO_API_KEY in the environment."""
import csv, json, os, sys, time, urllib.request
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
BASE = "https://apimgw.aeso.ca/public"

def get(start, end):
    req = urllib.request.Request(
        f"{BASE}/poolprice-api/v1.1/price/poolPrice?startDate={start}&endDate={end}",
        headers={"API-KEY": os.environ["AESO_API_KEY"], "User-Agent": "wind-shortfall-at-risk"})
    for wait in (5, 20, 60, None):
        try:
            with urllib.request.urlopen(req, timeout=60) as r:
                return json.load(r)["return"]["Pool Price Report"]
        except OSError as e:
            code = getattr(e, "code", None)
            if wait is None or code in (400, 401, 403, 404):
                raise SystemExit(f"AESO request failed for {start} to {end}: {e}")
            time.sleep(wait)

def main(folder, start):
    start, stop = date.fromisoformat(start), datetime.now(timezone.utc).date() - timedelta(days=1)
    rows = {}
    while start <= stop:
        end = min(start + timedelta(days=29), stop)
        for r in get(start, end):
            try:
                rows[r["begin_datetime_utc"]] = float(r["pool_price"])
            except (TypeError, ValueError):
                pass  # hour not settled yet
        start = end + timedelta(days=1)
        time.sleep(1)
    if not rows:
        raise SystemExit("AESO returned no prices")
    Path(folder).mkdir(parents=True, exist_ok=True)
    with open(Path(folder)/"poolprice.csv", "w", newline="") as f:
        csv.writer(f).writerows([("utc", "price"), *sorted(rows.items())])
    keys = sorted(rows)
    span = datetime.fromisoformat(keys[-1]) - datetime.fromisoformat(keys[0])
    print(f"saved {len(rows)} hourly prices, {keys[0]} to {keys[-1]}, missing {int(span.total_seconds()/3600)+1-len(rows)}")

if __name__ == "__main__":
    main(*sys.argv[1:3])
