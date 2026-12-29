import email.utils, gzip, http.server, sys, threading
from datetime import datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
import numpy as np, pytest
ROOT = Path(__file__).parents[1]
sys.path[:0] = [str(ROOT / "backtest"), str(ROOT / "collector")]
import collect, daily, score
from backtest import christoffersen, kupiec
from load import load

def test_loader_handles_aeso_quirks(tmp_path):
    (tmp_path / "Wind_Data_2023.csv").write_text(
        "FORECAST_DATE_LOCAL,FORECAST_DATE_GMT,MAX,MIN,OPT,MCR,ACTUAL \n"
        '2023-06-20 7:00,2023-06-20 13:00,2068.35,598.62,1392.95,3618,"1,238.82"\n'
        '"2023-06-20 8:00:00 AM","2023-06-20 2:00:00 PM","2100","569","1437","3618","1122.5"\n'
        "595831\n")
    d = load(tmp_path).dropna(subset=["utc"])
    assert d.ACTUAL.tolist() == [1238.82, 1122.5]
    assert d.utc.dt.hour.tolist() == [13, 14]

def test_curtailment_join(tmp_path):
    from curtailment import join
    (tmp_path / "Wind_Data_2025.csv").write_text(
        "FORECAST_DATE_LOCAL,FORECAST_DATE_GMT,MAX,MIN,OPT,MCR,ACTUAL\n"
        "2025-01-01 17:00,2025-01-02,900,500,800,1000,300\n"
        "2025-01-01 18:00,2025-01-02 01:00,900,500,800,1000,700\n")
    (tmp_path / "Constrained-MW-by-Planning-Area-and-Fuel-Type.csv").write_text(
        "Date (GMT),Date (MPT),Fuel Type,Planning Area,Constrained_MW,Minutes\n"
        "2025-01-02 00:00:00,2025-01-01 17:00:00,WIND,43,100,60\n"
        "2025-01-02 00:00:00,2025-01-01 17:00:00,WIND,53,50,60\n"
        "2025-01-02 01:00:00,2025-01-01 18:00:00,SOLAR,43,75,60\n")
    (tmp_path / "Hourly_Metered_Volumes_and_Pool_Price_and_AIL_2020-Jul2025.csv").write_text(
        "Date_Begin_GMT,ACTUAL_POOL_PRICE\n2025-01-02 0:00,12.5\n")
    d, _ = join(tmp_path, tmp_path)
    assert d.cut.tolist() == [150, 0]
    assert d.price.iloc[0] == 12.5

def test_kupiec():
    assert kupiec(50, 1000, .05) == pytest.approx(1)
    # Direct likelihood ratio for 70 breaches in 1000 at 5%
    lr = 2 * (70 * np.log(.07 / .05) + 930 * np.log(.93 / .95))
    from scipy.stats import chi2
    assert kupiec(70, 1000, .05) == pytest.approx(chi2.sf(lr, 1))

def test_christoffersen_flags_clusters():
    p, after = christoffersen(np.array(([1] * 5 + [0] * 95) * 20))
    assert p < 1e-6 and after == pytest.approx(.8)

@pytest.fixture
def server(monkeypatch, tmp_path):
    state = {"body": b"Forecast Transaction Date,Min\r\n" + b"x,1\r\n" * 30, "t": 1_800_000_000}
    class H(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            lm = email.utils.formatdate(state["t"], usegmt=True)
            same = self.headers.get("If-Modified-Since") == lm
            self.send_response(304 if same else 200)
            self.send_header("Last-Modified", lm)
            self.end_headers()
            if not same:
                self.wfile.write(state["body"])
        def log_message(self, *a): pass
    s = http.server.HTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=s.serve_forever, daemon=True).start()
    monkeypatch.setenv("no_proxy", "127.0.0.1")
    monkeypatch.setattr(collect, "BASE", f"http://127.0.0.1:{s.server_port}")
    monkeypatch.setattr(collect, "DATA", tmp_path)
    yield state, tmp_path
    s.shutdown()

def test_collector_keeps_every_version_once(server):
    state, data = server
    first = collect.fetch("wind_rpt_shortterm", None)
    assert collect.fetch("wind_rpt_shortterm", first) is None
    collect.fetch("wind_rpt_shortterm", None)          # restart: no duplicate
    state["t"] += 600
    collect.fetch("wind_rpt_shortterm", first)
    files = sorted(data.rglob("*.gz"))
    assert len(files) == 2
    assert gzip.decompress(files[0].read_bytes()) == state["body"]

def test_collector_rejects_error_pages(server):
    state, data = server
    state["body"] = b"<html>down</html>"
    with pytest.raises(ValueError):
        collect.fetch("wind_rpt_shortterm", None)
    assert not list(data.rglob("*.gz"))

def test_pool_prices_feed_cost(monkeypatch, tmp_path):
    import poolprice, pandas as pd
    from datetime import datetime, timedelta, timezone
    from cost import add_later_prices
    day = datetime.now(timezone.utc).date() - timedelta(days=40)
    calls = []
    def fake(a, b):
        calls.append((a, b))
        t = datetime(a.year, a.month, a.day)
        n = ((b - a).days + 1) * 24
        return [{"begin_datetime_utc": f"{t + timedelta(hours=i):%Y-%m-%d %H:%M}",
                 "pool_price": "-" if i == 0 else str(i)} for i in range(n)]
    monkeypatch.setattr(poolprice, "get", fake)
    monkeypatch.setattr(poolprice.time, "sleep", lambda s: None)
    poolprice.main(tmp_path, day.isoformat())
    assert len(calls) == 2 and calls[1][0] == calls[0][1] + timedelta(days=1)
    d = pd.DataFrame({"utc": pd.to_datetime([f"{day} 05:00", f"{day} 06:00"]), "price": [None, 99.0]})
    assert add_later_prices(d, tmp_path).price.tolist() == [5.0, 99.0]

HEAD = "Forecast Transaction Date,Min,Most Likely,Max,Actual,MCR,Pct Min,Pct Most Likely,Pct Max\r\n"
START = datetime(2027, 1, 10, 6)  # midnight in Alberta, in UTC

def save(data, issued, shift=6):
    """One hourly file: actuals rise 10 MW an hour, and the forecast misses by 50 MW plus 10 per hour ahead."""
    actual = lambda t: 1000 + 10 * (t - START).total_seconds() / 3600
    rows = ""
    for h in range(-3, 6):
        t = issued + timedelta(hours=h)
        seen = actual(t) if h < 0 else ""
        rows += f"{t - timedelta(hours=shift):%Y-%m-%d %H:%M},900,{actual(t) + 50 + 10 * h},2000,{seen},5684,0,0,0\r\n"
    p = data / "raw" / "wind_rpt_shortterm" / f"{issued:%Y-%m-%d}"
    p.mkdir(parents=True, exist_ok=True)
    (p / f"{issued:%Y%m%dT%H%M%SZ}_x.csv.gz").write_bytes(gzip.compress((HEAD + rows).encode()))

def test_scores_finished_days_once(tmp_path):
    for h in range(-12, 27):
        save(tmp_path, START + timedelta(hours=h))
    assert [r["day"] for r in score.score_new_days(tmp_path)] == ["2027-01-09"]  # the 10th needs one more hour
    save(tmp_path, START + timedelta(hours=27))
    assert [r["day"] for r in score.score_new_days(tmp_path)] == ["2027-01-10"]
    assert score.score_new_days(tmp_path) == []
    first, second = score.load_scores(tmp_path).values()
    assert first["expected"] == 72 and second["expected"] == 144
    table = score.combine([second], "wind_rpt_shortterm")
    assert [r["error"] for r in table] == [50, 60, 70, 80, 90, 100]
    assert [r["naive"] for r in table] == [10, 20, 30, 40, 50, 60]
    assert [r["n"] for r in table] == [24] * 6
    with open(tmp_path / "scores.jsonl", "a") as f:
        f.write('{"day": "2027-01-1')  # cut off by a power failure
    assert len(score.load_scores(tmp_path)) == 2

def test_scoring_reports_wrong_clock(tmp_path):
    for h in range(28):
        save(tmp_path, START + timedelta(hours=h), shift=-6 if h == 5 else 6)
    assert score.score_new_days(tmp_path)[0]["unreadable"] == 1

def test_trim_keeps_recent_and_unknown_folders(tmp_path):
    raw = tmp_path / "raw" / "wind_rpt_shortterm"
    for d in ("2024-12-30", "2025-01-10", "2025-01-11", "2027-01-11"):
        (raw / d).mkdir(parents=True)
        (raw / d / f"{d.replace('-', '')}T000000Z_x.csv.gz").write_bytes(b"x")
    (raw / "2024-notes").mkdir()
    (tmp_path / "scores.jsonl").write_text("keep")
    assert daily.trim(tmp_path, 730) == 2
    assert sorted(p.name for p in raw.iterdir()) == ["2024-notes", "2025-01-11", "2027-01-11"]
    assert (tmp_path / "scores.jsonl").exists()

def test_weekly_summary_and_single_warnings(monkeypatch, tmp_path):
    sent = []
    monkeypatch.setattr(collect, "alert", sent.append)
    clock = {"hour": 9}
    monkeypatch.setattr(daily.time, "gmtime", lambda *a: SimpleNamespace(tm_hour=clock["hour"]))
    for h in range(-3, 24 * 9):
        save(tmp_path, START + timedelta(hours=h))
        if h >= 0 and h % 24 == 5:
            (tmp_path / "heartbeat").touch()
            daily.step(tmp_path)
            daily.step(tmp_path)
    assert sent == []  # night time
    clock["hour"] = 17
    daily.step(tmp_path)
    daily.step(tmp_path)
    assert len(sent) == 1 and sent[0].startswith("Past 7 days")
    (tmp_path / "heartbeat").unlink()
    daily.step(tmp_path)
    daily.step(tmp_path)
    assert len(sent) == 2 and "stopped" in sent[1]
