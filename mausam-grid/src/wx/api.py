"""Mausam Grid web API + static UI.  Run: python -m wx.api  (http://127.0.0.1:8002)"""
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.staticfiles import StaticFiles

from . import config as C, pipeline as P, query as Q

WEB = Path(__file__).resolve().parents[2] / "web"
app = FastAPI(title="Mausam Grid API")


def _rows(sql, args=()):
    con = P.connect()
    try:
        return [dict(r) for r in con.execute(sql, args)]
    finally:
        con.close()


@app.get("/api/meta")
def meta():
    regions = [r["region_id"] for r in _rows("SELECT DISTINCT region_id FROM gold_actual_daily ORDER BY 1")]
    dates = _rows("SELECT MIN(date) lo, MAX(date) hi FROM gold_actual_daily")[0]
    metrics = [r["metric"] for r in _rows("SELECT DISTINCT metric FROM gold_actual_daily ORDER BY 1")]
    return {"regions": regions, "metrics": metrics, "dates": dates,
            "variables": {k: v[0] for k, v in C.VARIABLES.items()}}


@app.get("/api/series")
def series(region: str, metric: str, start: str, end: str, as_of: str | None = None):
    con = P.connect()
    try:
        actual = Q.region_daily(con, region, metric, start, end, as_of)
        fc = []
        for a in actual:
            f = Q.latest_forecast(con, region, metric, a["date"], as_of)
            fc.append({"date": a["date"], **(f or {"value": None})})
        return {"actual": actual, "forecast": fc}
    finally:
        con.close()


@app.get("/api/verification")
def verification(metric: str = "temperature_2m_mean"):
    con = P.connect()
    try:
        return Q.verification(con, metric)
    finally:
        con.close()


@app.get("/api/point")
def point(lat: float, lon: float, variable: str, valid_ts: str, kind: str = "actual", issue_ts: str | None = None):
    con = P.connect()
    try:
        return Q.point(con, lat, lon, variable, valid_ts, kind, issue_ts)
    except LookupError as e:
        raise HTTPException(404, str(e))
    except KeyError:
        raise HTTPException(400, "unknown variable")
    finally:
        con.close()


@app.get("/api/quality")
def quality():
    return _rows("SELECT * FROM dq_result ORDER BY status DESC, check_name LIMIT 500")


@app.get("/api/changes")
def changes(limit: int = 200):
    return _rows("SELECT * FROM gold_change_log ORDER BY change_id DESC LIMIT ?", (min(limit, 1000),))


@app.get("/api/regions.geojson")
def regions_geojson():
    import json
    return json.loads(C.BOUNDARIES.read_text(encoding="utf-8-sig"))


app.mount("/", StaticFiles(directory=WEB, html=True), name="web")

if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="127.0.0.1", port=8002)
