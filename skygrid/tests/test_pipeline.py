import gzip
import json
import shutil

import pytest

from wx import config as C, geo, pipeline as P, query as Q
from wx import demo


@pytest.fixture()
def env(tmp_path, monkeypatch):
    monkeypatch.setattr(C, "BRONZE_DIR", tmp_path / "bronze")
    inbox = tmp_path / "inbox"
    for n in ["ifs025_run_2026-12-11T0000.json.gz", "ifs025_run_2026-12-13T0000.json.gz"]:
        demo._add(inbox, n)
    demo.make_prelim(tmp_path / "pre.json.gz")
    demo._add(inbox, "pre.json.gz", src=tmp_path / "pre.json.gz",
              meta={"product": "ERA5_PRELIM", "known_ts": "2026-12-14T06:00:00", "fetch_ts": "2026-12-14T06:00:00"})
    return inbox, tmp_path / "t.db"


def test_weights_sum_to_one_and_cover_regions():
    for rid, w in geo.weights().items():
        assert abs(sum(w.values()) - 1) < 1e-9
    assert geo.coverage("GA") > C.COVERAGE_MIN and geo.coverage("TR") > C.COVERAGE_MIN
    assert geo.locate(15.4909, 73.8278) == "GA-NORTH_GOA"


def test_rerun_idempotent(env):
    inbox, db = env
    a = P.run(inbox, db)
    b = P.run(inbox, db)
    assert a["actual_inserted"] > 0 and a["forecast_inserted"] > 0
    assert b["files_new"] == 0 and b["actual_inserted"] == b["actual_updated"] == b["forecast_inserted"] == 0
    assert a["fingerprint"] == b["fingerprint"]


def test_corrupt_and_unit_change_quarantined(env, tmp_path):
    inbox, db = env
    demo._add(inbox, "bad.json.gz", payload=b"junk", meta={"product": "IFS025_RUN", "issue_ts": "2026-12-01T00:00:00",
                                                            "known_ts": "2026-12-01T07:00:00", "fetch_ts": "x"})
    with gzip.open(demo.RAW / "ifs025_run_2026-12-11T0000.json.gz", "rt", encoding="utf-8") as f:
        doc = json.load(f)
    doc["responses"][0]["hourly_units"]["temperature_2m"] = "°F"
    demo._add(inbox, "fahrenheit.json.gz", payload=gzip.compress(json.dumps(doc).encode()),
              meta={"product": "IFS025_RUN", "issue_ts": "2026-12-02T00:00:00", "known_ts": "2026-12-02T07:00:00", "fetch_ts": "x"})
    s = P.run(inbox, db)
    assert s["files_failed"] == 2 and s["files_new"] == 3


def test_final_replaces_preliminary_and_as_of_view(env):
    inbox, db = env
    P.run(inbox, db)
    con = P.connect(db)
    k = ("TR", "2026-12-10", "temperature_2m_mean")
    pre = Q.region_daily(con, "TR", k[2], k[1], k[1])[0]
    assert pre["product"] == "ERA5_PRELIM" and "PRELIMINARY" in pre["flag"]
    demo._add(inbox, "era5_2026-12-07_2026-12-13.json.gz")
    P.run(inbox, db)
    fin = Q.region_daily(con, "TR", k[2], k[1], k[1])[0]
    assert fin["product"] == "ERA5_FINAL" and "REVISED" in fin["flag"] and fin["version_no"] == 2
    assert fin["value"] == pytest.approx(pre["value"] - 0.8, abs=1e-6)
    old = Q.region_daily(con, "TR", k[2], k[1], k[1], as_of="2026-12-15T00:00:00")[0]
    assert old["value"] == pytest.approx(pre["value"])


def test_late_run_does_not_displace_newer_run(env):
    inbox, db = env
    P.run(inbox, db)
    con = P.connect(db)
    demo._add(inbox, "ifs025_run_2026-12-12T0000.json.gz", meta={"known_ts": "2026-12-13T08:00:00"})
    P.run(inbox, db)
    assert Q.latest_forecast(con, "TR", "temperature_2m_mean", "2026-12-14")["issue_ts"] == "2026-12-13T00:00:00"
    r = con.execute("SELECT flag FROM gold_forecast_daily WHERE issue_ts='2026-12-12T00:00:00' LIMIT 1").fetchone()
    assert "LATE_ARRIVAL" in r["flag"]
    asof = Q.latest_forecast(con, "TR", "temperature_2m_mean", "2026-12-14", as_of="2026-12-13T07:30:00")
    assert asof["issue_ts"] == "2026-12-13T00:00:00"


def test_point_query_bilinear_and_outside_grid(env):
    inbox, db = env
    demo._add(inbox, "era5_2026-12-07_2026-12-13.json.gz")
    P.run(inbox, db)
    con = P.connect(db)
    exact = Q.point(con, 15.5, 74.0, "temperature_2m", "2026-12-10T06:00")
    assert abs(sum(n["weight"] for n in exact["nodes"]) - 1) < 1e-6
    with pytest.raises(LookupError):
        Q.point(con, 28.6, 77.2, "temperature_2m", "2026-12-10T06:00")   # Delhi: outside the loaded grid


def test_gfs_wind_and_sample():
    from wx import gfs
    assert gfs.wind(3, 4)[0] == 5
    assert abs(gfs.wind(0, -5)[1]) < 1e-9          # wind from the north
    assert abs(gfs.wind(-1, 0)[1] - 90) < 1e-9     # wind from the east
    sample = __import__("json").loads(gfs.SAMPLE.read_text(encoding="utf-8"))
    assert set(sample["valid"][next(iter(sample["valid"]))]) >= set(C.STATES)


def test_region_hourly_winners_and_as_of(env):
    inbox, db = env
    P.run(inbox, db)
    con = P.connect(db)
    # fixture holds runs 2026-12-11 and 2026-12-13: on 13 Dec the early hours come from the 12-11 run
    # and the hours from 00 UTC onward also get the newer 12-13 run
    h = Q.region_hourly(con, "MH", "temperature_2m", "2026-12-13")
    assert len(h["hours"]) == 24 and h["n_hours_actual"] == 24
    assert h["hours"][12]["forecast"]["issue_ts"] == "2026-12-13T00:00:00"
    assert h["hours"][0]["forecast"]["issue_ts"] == "2026-12-11T00:00:00"
    assert h["n_runs"] == 2
    # before the 13 Dec run is known only the 12-11 run is visible
    old = Q.region_hourly(con, "MH", "temperature_2m", "2026-12-13", as_of="2026-12-13T06:00:00")
    assert all(x["forecast"]["issue_ts"] <= "2026-12-11T00:00:00" for x in old["hours"])
    # final ERA5 replaces preliminary for every hour
    demo._add(inbox, "era5_2026-12-07_2026-12-13.json.gz")
    P.run(inbox, db)
    h2 = Q.region_hourly(con, "MH", "temperature_2m", "2026-12-13")
    assert all(x["actual"]["product"] == "ERA5_FINAL" for x in h2["hours"])
    assert h2["hours"][6]["actual"]["value"] == pytest.approx(h["hours"][6]["actual"]["value"] - 0.8, abs=1e-6)
    old2 = Q.region_hourly(con, "MH", "temperature_2m", "2026-12-13", as_of="2026-12-15T00:00:00")
    assert old2["hours"][6]["actual"]["value"] == pytest.approx(h["hours"][6]["actual"]["value"])
