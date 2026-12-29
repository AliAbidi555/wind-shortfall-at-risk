import email.utils, gzip, http.server, sys, threading
from pathlib import Path
import numpy as np, pytest
ROOT = Path(__file__).parents[1]
sys.path[:0] = [str(ROOT / "backtest"), str(ROOT / "collector")]
import collect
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
