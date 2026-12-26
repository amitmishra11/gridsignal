"""SkyGrid API + web app.

Run: python -m app   (or: uvicorn app.main:app --port 8000)  ->  http://127.0.0.1:8000
Docs: /docs
"""
from __future__ import annotations

import asyncio
from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException, Query
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles

from . import WEB, demo_runner, weather

# Windows registries sometimes map .js to text/plain, which breaks ES module loading.
import mimetypes

for _ext, _type in ((".js", "text/javascript"), (".mjs", "text/javascript"), (".css", "text/css"),
                    (".svg", "image/svg+xml"), (".json", "application/json"),
                    (".geojson", "application/geo+json")):
    mimetypes.add_type(_type, _ext)

DESCRIPTION = (
    "SkyGrid turns ERA5 reanalysis and ECMWF IFS forecast runs into hourly weather for districts, "
    "states and any point. It keeps bronze, silver and gold layers, preserves every source version, "
    "and exposes quality flags, lineage, as-of replay and a rule-based Q&A agent."
)


@asynccontextmanager
async def lifespan(app: FastAPI):
    # Build the warehouse from bundled samples on the first run (about 2-4 minutes; warmed once).
    await asyncio.to_thread(weather.ensure)
    yield


app = FastAPI(title="SkyGrid API", version="2.0.0", description=DESCRIPTION, lifespan=lifespan)


def _bad(e: Exception):
    return HTTPException(400, str(e))


def _not_found(e: Exception):
    return HTTPException(404, str(e))


@app.get("/api/health", tags=["meta"])
def health():
    return {"status": "ok", "weather_db": weather.C.DB_PATH.exists()}


@app.get("/api/overview", tags=["meta"])
def overview():
    w = weather.meta()
    ver = weather.verification("temperature_2m_mean")
    lead1 = next((r for r in ver["by_lead"] if r["lead_days"] == 1), None)
    return {
        "brand": "SkyGrid",
        "tagline": "Hourly weather for districts, states and any point.",
        "weather": {
            "name": "SkyGrid", "kind": "Weather", "title": w["title"],
            "states": [s["name"] for s in w["states"]], "regions": w["counts"]["regions"],
            "districts": w["counts"]["districts"],
            "window": {"start": w["dates"]["lo"], "end": w["dates"]["hi"], "days": w["dates"]["days"]},
            "variables": w["counts"]["variables"], "forecast_runs": w["counts"]["runs"],
            "actual_rows": w["counts"]["actual_rows"], "forecast_rows": w["counts"]["forecast_rows"],
            "temp_mae_lead1": lead1["mae"] if lead1 else None,
            "temp_unit": "degC", "latest_run": w["latest_run"],
            "fingerprint": w["fingerprint"],
            "sources": "ERA5 reanalysis + ECMWF IFS 00Z runs (NOAA GFS as comparison)",
        },
    }


@app.get("/api/weather/meta", tags=["SkyGrid"])
def weather_meta():
    return weather.meta()


@app.get("/api/weather/series", tags=["SkyGrid"])
def weather_series(region: str, metric: str, start: str, end: str, as_of: str | None = None):
    try:
        return weather.series(region, metric, start, end, as_of)
    except KeyError as e:
        raise _not_found(e)
    except ValueError as e:
        raise _bad(e)


@app.get("/api/weather/vintages", tags=["SkyGrid"])
def weather_vintages(region: str, metric: str, date: str, as_of: str | None = None):
    try:
        return weather.vintages(region, metric, date, as_of)
    except ValueError as e:
        raise _bad(e)


@app.get("/api/weather/hourly", tags=["SkyGrid"])
def weather_hourly(region: str, variable: str, date: str, as_of: str | None = None):
    try:
        return weather.hourly(region, variable, date, as_of)
    except KeyError as e:
        raise _not_found(e)
    except ValueError as e:
        raise _bad(e)


@app.get("/api/weather/verification", tags=["SkyGrid"])
def weather_verification(metric: str = "temperature_2m_mean"):
    return weather.verification(metric)


@app.get("/api/weather/point", tags=["SkyGrid"])
def weather_point(lat: float, lon: float, variable: str, valid_ts: str,
                  kind: str = "actual", issue_ts: str | None = None):
    try:
        return weather.point(lat, lon, variable, valid_ts, kind, issue_ts)
    except LookupError as e:
        raise _not_found(e)
    except (KeyError, ValueError) as e:
        raise _bad(e)


@app.get("/api/weather/map_values", tags=["SkyGrid"])
def weather_map_values(metric: str, date: str, as_of: str | None = None):
    try:
        return weather.map_values(metric, date, as_of)
    except ValueError as e:
        raise _bad(e)


@app.get("/api/weather/analytics", tags=["SkyGrid"])
def weather_analytics():
    return weather.analytics()


@app.get("/api/weather/quality", tags=["SkyGrid"])
def weather_quality():
    return weather.quality()


@app.get("/api/weather/changes", tags=["SkyGrid"])
def weather_changes(limit: int = 200):
    return weather.changes(limit)


@app.get("/api/weather/runs", tags=["SkyGrid"])
def weather_runs():
    return weather.runs()


@app.get("/api/weather/sources", tags=["SkyGrid"])
def weather_sources():
    return weather.sources()


@app.get("/api/weather/regions.geojson", tags=["SkyGrid"])
def weather_regions():
    import json
    return json.loads(weather.C.BOUNDARIES.read_text(encoding="utf-8-sig"))


@app.get("/api/weather/ask", tags=["SkyGrid"])
def weather_ask(q: str = Query(..., min_length=1)):
    return weather.ask(q)


@app.post("/api/weather/demo", tags=["SkyGrid"])
def weather_demo():
    try:
        return demo_runner.run_weather_demo()
    except RuntimeError as e:
        raise HTTPException(409, str(e))


@app.exception_handler(500)
def internal_error(request, exc):
    return JSONResponse(status_code=500, content={"detail": "Internal error. Check the server log."})


# Static frontend (mount last so /api and /docs keep priority)
app.mount("/", StaticFiles(directory=str(WEB), html=True), name="web")


if __name__ == "__main__":
    import uvicorn
    uvicorn.run("app.main:app", host="127.0.0.1", port=8000)
