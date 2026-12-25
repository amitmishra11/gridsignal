"""API tests for the unified GridSignal app.

Both warehouses are read from the local build (the app builds a missing warehouse on first use).
The slow demo endpoints (POST /api/*/demo) are not run here.
"""
import re

import pytest
from fastapi.testclient import TestClient

from app.main import app


@pytest.fixture(scope="module")
def client():
    with TestClient(app) as c:
        yield c


def test_index_serves_hashed_assets_with_js_mime(client):
    r = client.get("/")
    assert r.status_code == 200
    assert '<div id="root">' in r.text
    m = re.search(r'src="(/assets/index-[^"]+\.js)"', r.text)
    assert m, "built React bundle not referenced from app/web/index.html"
    js = client.get(m.group(1))
    assert js.status_code == 200
    assert js.headers["content-type"].startswith("text/javascript"), js.headers["content-type"]


def test_overview(client):
    r = client.get("/api/overview")
    assert r.status_code == 200
    j = r.json()
    assert j["power"]["gold_rows"] == 35
    assert j["weather"]["regions"] == 54
    assert j["weather"]["forecast_runs"] == 10


# --------------------------------------------------------------------------- GridPulse
def test_power_meta_daily_and_lineage(client):
    meta = client.get("/api/power/meta").json()
    assert len(meta["states"]) == 5
    assert len(meta["dates"]) == 7
    assert meta["counts"]["gold_rows"] == 35

    daily = client.get("/api/power/daily").json()
    assert isinstance(daily, list) and len(daily) == 35

    assert client.get("/api/power/lineage").status_code == 422
    lin = client.get("/api/power/lineage", params={"state": "MH", "date": "2025-11-18"})
    assert lin.status_code == 200
    assert lin.json()["gold"]["energy_met_mu"] == pytest.approx(524.7)


def test_power_summary_changes_runs_sources(client):
    assert client.get("/api/power/summary").status_code == 200
    ch = client.get("/api/power/changes").json()
    assert ch["counts"].get("INSERT", 0) >= 35
    runs = client.get("/api/power/runs").json()
    assert runs["fingerprint"]
    src = client.get("/api/power/sources").json()
    assert len(src["files"]) == 14


def test_power_ask_has_rows_flags_and_caveat(client):
    r = client.get("/api/power/ask", params={"q": "What was the energy required in Goa on 21 Nov 2025?"})
    assert r.status_code == 200
    j = r.json()
    assert "Goa 2025-11-21" in j["answer"]
    assert "Caveat" in j["answer"]
    assert j["rows"], "agent must return the rows it used"
    assert any("LATE_ARRIVAL" in str(f.get("flag")) for f in j["flags"])


# --------------------------------------------------------------------------- SkyGrid
def test_weather_meta_counts(client):
    meta = client.get("/api/weather/meta").json()
    c = meta["counts"]
    assert c["regions"] == 54 and c["states"] == 4 and c["districts"] == 50
    assert c["runs"] == 10 and c["metrics"] == 11 and c["variables"] == 7
    assert c["actual_rows"] == 4752 and c["forecast_rows"] == 29700
    assert meta["dates"]["lo"] == "2026-12-07" and meta["dates"]["hi"] == "2026-12-13"


def test_weather_series_and_as_of_replay(client):
    base = {"region": "TR", "metric": "temperature_2m_mean", "start": "2026-12-07", "end": "2026-12-13"}
    r = client.get("/api/weather/series", params=base).json()
    assert len(r["actual"]) == 7
    assert all(a["product"] == "ERA5_FINAL" for a in r["actual"])
    assert any(f["value"] is not None for f in r["forecast"])

    # Before final ERA5 was known: no reanalysis, forecasts still visible (as-of replay).
    as_of = {"as_of": "2026-12-18T23:00:00"}
    r2 = client.get("/api/weather/series", params={**base, **as_of}).json()
    assert r2["actual"] == []
    assert len([f for f in r2["forecast"] if f["value"] is not None]) == 7
    assert len(r2["current"]) == 7

    # Mid-period: only runs known by then are visible.
    r3 = client.get("/api/weather/series", params={**base, "as_of": "2026-12-10T06:00:00"}).json()
    known = [f for f in r3["forecast"] if f["value"] is not None]
    assert known and all(f["known_ts"] <= "2026-12-10T06:00:00" for f in known)
    assert all(f["issue_ts"] <= "2026-12-09T00:00:00" for f in known)


def test_weather_vintages(client):
    r = client.get("/api/weather/vintages", params={"region": "TR", "metric": "temperature_2m_mean", "date": "2026-12-14"}).json()
    runs = r["runs"]
    assert runs and runs[0]["latest"] is True and sum(1 for x in runs if x["latest"]) == 1
    issues = [x["issue_ts"] for x in runs]
    assert issues == sorted(issues, reverse=True)

    before_late = client.get("/api/weather/vintages",
                             params={"region": "TR", "metric": "temperature_2m_mean", "date": "2026-12-14",
                                     "as_of": "2026-12-12T06:00:00"}).json()
    assert before_late["latest_issue_ts"] == "2026-12-11T00:00:00"


def test_weather_verification(client):
    v = client.get("/api/weather/verification", params={"metric": "temperature_2m_mean"}).json()
    assert v["info"]["unit"] == "°C"
    assert len(v["by_lead"]) == 3
    assert all(x["mae"] > 0 and x["n"] > 0 for x in v["by_lead"])
    assert "not truth against weather stations" in v["note"]


def test_weather_point_and_out_of_grid(client):
    p = {"lat": 15.4909, "lon": 73.8278, "variable": "temperature_2m", "valid_ts": "2026-12-10T06:00"}
    r = client.get("/api/weather/point", params=p)
    assert r.status_code == 200
    j = r.json()
    assert j["value"] == pytest.approx(31.092, abs=0.01)
    assert j["region"] == "GA-NORTH_GOA" and len(j["nodes"]) == 4
    assert sum(n["weight"] for n in j["nodes"]) == pytest.approx(1.0, abs=1e-6)

    f = client.get("/api/weather/point", params={**p, "valid_ts": "2026-12-14T06:00", "kind": "forecast"})
    assert f.status_code == 200 and f.json()["issue_ts"]

    out = client.get("/api/weather/point", params={**p, "lat": 5.0, "lon": 70.0})
    assert out.status_code == 404

    bad = client.get("/api/weather/point", params={**p, "variable": "pressure"})
    assert bad.status_code == 404


def test_weather_map_values_geojson_and_analytics(client):
    mv = client.get("/api/weather/map_values", params={"metric": "temperature_2m_mean", "date": "2026-12-10"}).json()
    assert len(mv["values"]) == 54
    assert mv["min"] is not None and mv["max"] is not None

    geo = client.get("/api/weather/regions.geojson").json()
    assert len(geo["features"]) == 54
    assert geo["metadata"]["boundaryIDs"]["ADM2"] and geo["metadata"]["licence"]["ADM2"]

    a = client.get("/api/weather/analytics").json()
    assert len(a["district_temperature"]) == 50
    p = a["precipitation"]
    assert len(p["districts"]) == 50 and len(p["buckets"]) == 6
    assert len(a["ghi"]) == 4 and len(a["wind"]) == 4
    assert len(a["verification"]["by_lead"]) == 3
    assert a["example_point"] and a["example_point"]["unit"] == "°C"


def test_weather_changes_quality_runs_sources(client):
    ch = client.get("/api/weather/changes").json()
    assert ch["counts"].get("INSERT", 0) > 0
    q = client.get("/api/weather/quality").json()
    assert isinstance(q, list) and len(q) > 0
    runs = client.get("/api/weather/runs").json()
    assert runs["runs"] and runs["fingerprint"]
    src = client.get("/api/weather/sources").json()
    assert len(src["files"]) == 11 and src["boundary_summary"]["districts"] == 50


def test_weather_hourly(client):
    r = client.get("/api/weather/hourly", params={"region": "MH", "variable": "temperature_2m", "date": "2026-12-10"})
    assert r.status_code == 200
    j = r.json()
    assert len(j["hours"]) == 24 and j["unit"] == "°C"
    assert j["n_hours_actual"] == 24 and j["n_hours_forecast"] == 24
    assert j["hours"][0]["valid_ts"] == "2026-12-09T19:00"
    assert all(h["actual"]["product"] == "ERA5_FINAL" for h in j["hours"])
    first = j["hours"][12]
    assert first["forecast"]["issue_ts"] == "2026-12-10T00:00:00"
    assert first["forecast"]["lead_hours"] == 7
    assert first["forecast_runs"] >= 3
    # early partial day: only 19 valid hours
    part = client.get("/api/weather/hourly", params={"region": "MH", "variable": "temperature_2m", "date": "2026-12-07"}).json()
    assert part["n_hours_actual"] == 19
    # as-of replay: before the 10 Dec run was known, an older run is the default
    old = client.get("/api/weather/hourly", params={"region": "MH", "variable": "temperature_2m", "date": "2026-12-10",
                                                     "as_of": "2026-12-10T06:00:00"}).json()
    assert all(h["forecast"]["issue_ts"] <= "2026-12-09T00:00:00" for h in old["hours"])
    assert old["n_hours_actual"] == 0
    assert client.get("/api/weather/hourly", params={"region": "XX", "variable": "temperature_2m", "date": "2026-12-10"}).status_code == 404
    assert client.get("/api/weather/hourly", params={"region": "MH", "variable": "pressure", "date": "2026-12-10"}).status_code == 404


def test_weather_ask_point_and_verification(client):
    r = client.get("/api/weather/ask", params={"q": "How accurate is the 2-day temperature forecast?"}).json()
    assert r["kind"] == "verification" and len(r["rows"]) == 3
    assert r["caveat"] and "ERA5" in r["caveat"]

    pt = client.get("/api/weather/ask", params={"q": "Point query at 15.4909, 73.8278 on 10 Dec 2026 06:00 UTC"}).json()
    assert pt["kind"] == "point" and pt["rows"][0]["unit"] == "°C"
    assert pt["rows"][0]["value"] == pytest.approx(31.092, abs=0.01)

    sk = client.get("/api/weather/ask", params={"q": "What was the temperature in Sikkim on 10 Dec 2026?"}).json()
    assert "Sikkim" in sk["answer"]
