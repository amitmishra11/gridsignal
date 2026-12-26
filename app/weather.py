"""Read-side service for SkyGrid: series with as-of replay, forecast vintages, verification,
point queries, map values, the analyses, provenance and Q&A."""
from __future__ import annotations

import json
from datetime import date, datetime, timedelta

from . import ROOT  # noqa: F401  (sets sys.path for wx)
from wx import agent as A, config as C, geo, pipeline as P, query as Q

PRODUCT = "SkyGrid"
VAR_LABEL = {
    "temperature_2m": "2 m temperature", "wind_speed_10m": "10 m wind speed",
    "wind_speed_100m": "100 m wind speed", "precipitation": "precipitation",
    "shortwave_radiation": "solar radiation (GHI)", "cloud_cover": "cloud cover",
    "dew_point_2m": "2 m dewpoint",
}
VAR_PLAIN = {
    "temperature_2m": "temperature", "wind_speed_10m": "wind speed", "wind_speed_100m": "100 m wind speed",
    "precipitation": "precipitation", "shortwave_radiation": "solar radiation", "cloud_cover": "cloud cover",
    "dew_point_2m": "dewpoint",
}
AGG_LABEL = {"mean": "daily mean", "min": "daily min", "max": "daily max", "sum": "daily total"}

SOURCES = {
    "reanalysis": {
        "name": "ERA5 reanalysis (0.25 deg, hourly)",
        "publisher": "ECMWF / Copernicus Climate Change Service, via the Open-Meteo archive API",
        "report": "Reanalysis of historical weather; 'what happened'.",
        "url": "https://archive-api.open-meteo.com/v1/archive?models=era5",
        "used_for": "Observed/actual hourly weather for every region and grid node (7 full IST days, 2026-12-07..13). Acquisition requests 2026-12-06..13 UTC and trims to 2026-12-06 19:00..2026-12-13 18:00 UTC, so every IST day has 24 valid hours.",
        "status": "Final ERA5 (tier 2). A synthetic preliminary snapshot (ERA5_PRELIM, tier 1) is used only in the reliability demo as a correction test fixture; it is not a captured preliminary ERA5 publication. Final always replaces preliminary.",
        "units": "degC (temperature, dewpoint), km/h (wind speed), mm (precipitation, accumulated over the preceding hour), W/m2 (shortwave radiation, mean over the preceding hour), % (cloud cover).",
        "gaps": "A reanalysis is not station data: it is smoother and underestimates local extremes, especially convective rain in hilly terrain. ERA5 is published with a latency of about 5 days.",
        "automation": "`python -m wx acquire --era5 2026-12-07 2026-12-13` (IST dates; the UTC request is 6-13 Dec and is trimmed to 6 Dec 19:00-13 Dec 18:00 UTC); raw responses are archived with request URL, model and fetch time in bronze.",
    },
    "forecast": {
        "name": "ECMWF IFS 0.25 deg forecast runs (00 UTC)",
        "publisher": "ECMWF, via the Open-Meteo single-runs API",
        "report": "One file per model run; 'what did we expect, based on information available then'.",
        "url": "https://single-runs-api.open-meteo.com/v1/forecast?models=ecmwf_ifs025&run=...",
        "used_for": "Ten 00 UTC runs (2026-12-04..13: one a day from three days before the 7 Dec period to its last day), 96 UTC hours each (4 days, so at least three days ahead); on IST civil days a run spans 5 dates (lead 0-4) with the edge dates PARTIAL_DAY. Every target hour is covered by several runs and all vintages are kept.",
        "status": "Forecast run, tier 1; a re-delivered run replaces itself, runs never overwrite each other.",
        "units": "Same canonical units as ERA5 after harmonisation by the provider; unit drift is rejected as a hard validation error.",
        "gaps": "Third-party redistribution layer; provider methodology changes are not detectable. Runs are 0.25 deg (~25 km), so small districts share cells.",
        "automation": "`python -m wx acquire --runs 2026-12-04T00:00 2026-12-13T00:00`; archived in bronze with issue time and known time.",
    },
    "boundaries": {
        "name": "geoBoundaries gbOpen India ADM1 + ADM2",
        "publisher": "geoBoundaries (William & Mary geoLab); ADM1: DataMeet India community; ADM2: Pathways Data Pvt. Ltd. / lgdirectory.gov.in",
        "report": "State and district polygons for all districts and the states of Goa, Tripura, Maharashtra and Sikkim (50 districts + 4 states = 54 regions).",
        "url": "https://www.geoboundaries.org/",
        "licence": "ADM1: Creative Commons Attribution 2.5 India (CC BY 2.5 IN); ADM2: Open Data Commons Open Database License 1.0 (ODbL 1.0)",
        "version": "gbOpen IND ADM1 (boundary ID IND-ADM1-93758946, year represented 2011) + ADM2 (boundary ID IND-ADM2-76128533, year represented 2021), retrieved 2026-12-23; full metadata is stored in data/boundaries/regions.geojson (top-level 'metadata'). The ADM2 release lists 4 Sikkim districts; the 2 created in 2021 (Pakyong, Soreng) are not in it.",
        "snapshot_choice": "We retain this 2021 ADM2 snapshot deliberately. All four states use one consistent geoBoundaries release, with the boundary version recorded in the data contract. The 4 Sikkim districts are the districts in that release; adding Pakyong and Soreng would require a newer ADM2 snapshot and a versioned rebuild for all states.",
        "used_for": "Area weights (cell intersect region x cos(lat)), coastline handling (only land inside the polygon counts) and point-in-region lookup.",
        "gaps": "Boundaries change over time; districts smaller than a 0.25 deg cell share values (Mumbai fits in 2 cells). Districts are assigned to a state by a representative point in the ADM1 polygon. The retained 2021 ADM2 snapshot has 4 Sikkim districts and does not list Pakyong or Soreng.",
        "automation": "Downloaded once and bundled; refresh requires a new snapshot and a rebuild (boundary version is part of the data contract).",
    },
    "second_provider": {
        "name": "NOAA GFS 0.25 deg (GRIB2)",
        "publisher": "NOAA NOMADS / AWS Open Data",
        "report": "Second forecast provider, read as real GRIB2 via byte ranges and cfgrib/xarray.",
        "url": "https://noaa-gfs-bdp-pds.s3.amazonaws.com/",
        "used_for": "Independent forecast-vs-ERA5 comparison with one bundled cropped run (2026-12-07 00Z); not yet a full versioned pipeline product.",
        "status": "Comparison sample only; rebuild with requirements-gfs.txt and `python -m wx.gfs_cli`.",
        "units": "Converted to degC and km/h; wind speed and direction derived from u/v components.",
        "gaps": "One run, five lead times - illustrative, not an operational stream.",
        "automation": "`python -m wx.gfs_cli` (needs cfgrib + eccodes).",
    },
    "mapping": [
        {"variable": "2 m temperature", "source_field": "temperature_2m", "canonical_unit": "degC", "daily": "mean, min, max"},
        {"variable": "2 m dewpoint", "source_field": "dew_point_2m", "canonical_unit": "degC", "daily": "mean"},
        {"variable": "10 m wind", "source_field": "wind_speed_10m (derived from 10 m u/v in GFS)", "canonical_unit": "km/h", "daily": "mean, max"},
        {"variable": "100 m wind", "source_field": "wind_speed_100m (derived from 100 m u/v in GFS)", "canonical_unit": "km/h", "daily": "mean, max"},
        {"variable": "Precipitation", "source_field": "precipitation (mm, preceding hour)", "canonical_unit": "mm", "daily": "sum"},
        {"variable": "Cloud cover", "source_field": "cloud_cover (%)", "canonical_unit": "%", "daily": "mean"},
        {"variable": "Solar radiation (GHI)", "source_field": "shortwave_radiation (W/m2, preceding-hour mean)", "canonical_unit": "W/m2", "daily": "mean; kWh/m2 from the hourly sum / 1000"},
    ],
    "notes": [
        "Sample known_ts values are nominal (forecast runs: issue + 7 h; final ERA5: 2026-12-19) because the sample files were fetched after the fact (forecast runs 2026-12-23; ERA5 2026-12-26); the real fetch time is kept in fetch_ts. Live acquisition uses the true fetch time.",
        "The preliminary ERA5 snapshot used in the reliability demo is a reproducible synthetic test fixture (final values +0.8 degC, rain x1.3, wind x1.05). It is not evidence of processing an actual preliminary-to-final ERA5 publication; no real preliminary capture exists.",
        "Hourly values are stored in UTC; daily metrics are IST civil days. Acquisition trims the ERA5 request to 2026-12-06 19:00..2026-12-13 18:00 UTC, so all seven declared IST days (7-13 Dec) have 24 valid hours and there are no PARTIAL_DAY actual rows. Forecast runs still have PARTIAL_DAY edge dates.",
        "Area weighting uses polygon intersection x cos(latitude) (planar, not geodesic); a coastal cell contributes in proportion to the land share inside the polygon.",
        "Hours need at least 90% of the region's weight to be valid, otherwise the hour is dropped. Points outside the loaded grid raise an error instead of extrapolating.",
    ],
}


def ensure() -> bool:
    """Build the weather warehouse when missing and make sure point lookups are indexed."""
    built = False
    if not C.DB_PATH.exists():
        P.run()
        built = True
    con = P.connect()
    try:
        if not con.execute("SELECT 1 FROM sqlite_master WHERE type='index' AND name='ix_sg_point'").fetchone():
            con.execute("CREATE INDEX IF NOT EXISTS ix_sg_point ON silver_grid(lat, lon, variable, valid_ts)")
            con.commit()
    finally:
        con.close()
    return built


def _rows(con, sql, args=()):
    return [dict(r) for r in con.execute(sql, args)]


def _round(x, n=3):
    return None if x is None else round(float(x), n)


def metric_info(metric: str) -> dict:
    var, agg = metric.rsplit("_", 1)
    unit = C.VARIABLES.get(var, ("",))[0]
    return {"key": metric, "variable": var, "agg": agg, "unit": unit,
            "variable_label": VAR_LABEL.get(var, var),
            "label": f"{VAR_LABEL.get(var, var)} ({AGG_LABEL.get(agg, agg)}, {unit})",
            "short_label": f"{VAR_PLAIN.get(var, var)} {AGG_LABEL.get(agg, agg)}"}


def _regions_meta():
    return [{"region_id": rid, "name": r["name"], "level": r["level"], "state": r["state"]}
            for rid, r in geo.regions().items()]


def meta():
    con = P.connect()
    try:
        regions = _regions_meta()
        data_lo, data_hi, data_days = con.execute(
            "SELECT MIN(date), MAX(date), COUNT(DISTINCT date) FROM gold_actual_daily").fetchone()
        # Declared analysis window comes from the archived ERA5 request (IST dates); full days are those with 24 h.
        win = {"start": data_lo, "end": data_hi}
        mf = C.SAMPLES_DIR / "manifest.jsonl"
        if mf.exists():
            for line in mf.read_text(encoding="utf-8-sig").splitlines():
                if line.strip():
                    m = json.loads(line)
                    if m.get("product") == "ERA5_FINAL" and m.get("start") and m.get("end"):
                        win = {"start": m["start"], "end": m["end"]}
        in_win = con.execute("SELECT COUNT(DISTINCT date) FROM gold_actual_daily WHERE date BETWEEN ? AND ?",
                             (win["start"], win["end"])).fetchone()[0]
        partial_days = [r[0] for r in con.execute(
            "SELECT DISTINCT date FROM gold_actual_daily WHERE flag LIKE '%PARTIAL_DAY%' ORDER BY 1")]
        dates = {"lo": win["start"], "hi": win["end"], "days": in_win,
                 "data_lo": data_lo, "data_hi": data_hi, "data_days": data_days, "partial_days": partial_days}
        lo, hi, ndays = data_lo, data_hi, data_days
        metrics = [metric_info(m["metric"]) for m in _rows(
            con, "SELECT DISTINCT metric FROM gold_actual_daily ORDER BY metric")]
        order = {v: i for i, v in enumerate(C.VARIABLES)}
        metrics.sort(key=lambda m: (order.get(m["variable"], 99), ("mean", "min", "max", "sum").index(m["agg"])
                                    if m["agg"] in ("mean", "min", "max", "sum") else 9))
        runs = _rows(con, "SELECT issue_ts, COUNT(*) rows, MAX(known_ts) known_ts, "
                          "SUM(CASE WHEN flag LIKE '%LATE_ARRIVAL%' THEN 1 ELSE 0 END) late_rows, "
                          "MIN(lead_days) min_lead, MAX(lead_days) max_lead "
                          "FROM gold_forecast_daily GROUP BY issue_ts ORDER BY issue_ts")
        files = _rows(con, "SELECT file_id, file_name, product, issue_ts, known_ts, fetch_ts, status, error, size_bytes "
                           "FROM bronze_file ORDER BY COALESCE(known_ts, fetch_ts), file_name")
        counts = {
            "actual_rows": con.execute("SELECT COUNT(*) FROM gold_actual_daily").fetchone()[0],
            "forecast_rows": con.execute("SELECT COUNT(*) FROM gold_forecast_daily").fetchone()[0],
            "regions": len(regions), "states": sum(1 for r in regions if r["level"] == "state"),
            "districts": sum(1 for r in regions if r["level"] == "district"),
            "metrics": len(metrics), "variables": len(C.VARIABLES), "runs": len(runs),
            "files": len(files), "files_failed": sum(1 for f in files if f["status"] == "FAILED"),
            "hours": con.execute("SELECT COUNT(DISTINCT valid_ts) FROM silver_region_hourly").fetchone()[0],
            "corrections": con.execute("SELECT COUNT(*) FROM gold_change_log WHERE change_type='CORRECTION'").fetchone()[0],
            "late_rows": con.execute("SELECT COUNT(*) FROM gold_forecast_daily WHERE flag LIKE '%LATE_ARRIVAL%'").fetchone()[0],
        }
        # As-of presets derived from real known_ts values in the warehouse
        presets = []
        actual_known = con.execute("SELECT MAX(known_ts) FROM gold_actual_daily").fetchone()[0] or \
            con.execute("SELECT MAX(known_ts) FROM silver_region_hourly").fetchone()[0]
        if runs:
            def minus_hour(ts, h=1):
                return (datetime.fromisoformat(ts) - timedelta(hours=h)).isoformat(timespec="seconds")
            latest = runs[-1]
            presets.append({"key": "before_latest_run", "value": minus_hour(latest["known_ts"]),
                            "label": f"Before the {latest['issue_ts'][:10]} 00Z run was known"})
            mid = runs[max(0, len(runs) - 4)]
            presets.append({"key": "mid_period", "value": minus_hour(mid["known_ts"]),
                            "label": f"Mid-period: before the {mid['issue_ts'][:10]} 00Z run was known"})
        if actual_known:
            presets.append({"key": "before_final_actual", "value": minus_hour(actual_known),
                            "label": "Before final ERA5 was known (forecasts only)"})
        return {
            "product": PRODUCT, "title": "Hourly weather for districts, states and any point",
            "regions": regions, "states": [r for r in regions if r["level"] == "state"],
            "districts": [r for r in regions if r["level"] == "district"],
            "dates": dates,
            "metrics": metrics,
            "variables": {k: {"unit": v[0], "label": VAR_LABEL.get(k, k)} for k, v in C.VARIABLES.items()},
            "runs": runs, "files": files, "counts": counts,
            "as_of_presets": presets,
            "products": C.PRODUCTS,
            "fingerprint": P.fingerprint(con),
            "latest_run": runs[-1] if runs else None,
        }
    finally:
        con.close()


def _valid_iso_date(s: str) -> str:
    return date.fromisoformat(s).isoformat()


def _agg_vals(vals, how):
    if how == "sum":
        return float(sum(vals))
    if how == "min":
        return float(min(vals))
    if how == "max":
        return float(max(vals))
    return float(sum(vals) / len(vals))


def _asof_series(con, region, metric, days, as_of):
    """As-of replay for one region and metric.

    Same rules as pipeline.best_hourly / build_actual / build_forecast, but the hourly
    rows are filtered in SQL to the one region and variable, so replay stays interactive.
    """
    var, how = metric.rsplit("_", 1)

    def ist_date(ts):
        return (datetime.fromisoformat(ts) + timedelta(minutes=C.IST_OFFSET_MIN)).date().isoformat()

    def ph(n):
        return ",".join("?" * n)

    # Actual: per hour the highest product tier wins, then the latest known time; rows known
    # after as_of are ignored.
    aprods = [p for p, d in C.PRODUCTS.items() if d["kind"] == "actual"]
    best = {}
    for r in con.execute(
        "SELECT product, known_ts, valid_ts, value FROM silver_region_hourly "
        f"WHERE region_id=? AND variable=? AND known_ts<=? AND product IN ({ph(len(aprods))})",
        [region, var, as_of, *aprods],
    ):
        rank = (C.PRODUCTS[r["product"]]["tier"], r["known_ts"])
        k = r["valid_ts"]
        if k not in best or rank > best[k][0]:
            best[k] = (rank, r["product"], r["known_ts"], r["value"])
    buckets = {}
    for ts, (_rank, prod, known, val) in best.items():
        buckets.setdefault(ist_date(ts), []).append((val, prod, known))
    actual = []
    for d in sorted(buckets):
        if not days[0] <= d <= days[-1]:
            continue
        items = buckets[d]
        prod = "ERA5_PRELIM" if any(i[1] == "ERA5_PRELIM" for i in items) else "ERA5_FINAL"
        fl = []
        if prod == "ERA5_PRELIM":
            fl.append("PRELIMINARY")
        if len(items) < C.MIN_HOURS_FULL_DAY:
            fl.append("PARTIAL_DAY")
        actual.append({"date": d, "value": _agg_vals([i[0] for i in items], how), "product": prod,
                       "known_ts": max(i[2] for i in items), "flag": "|".join(fl) or "OK",
                       "n_hours": len(items), "version_no": None})

    # Forecast: per (run, hour) the latest known time wins. A daily forecast row needs a full
    # day of hours; the latest-issued eligible run is the default forecast for that day.
    fprods = [p for p, d in C.PRODUCTS.items() if d["kind"] == "forecast"]
    fbest = {}
    for r in con.execute(
        "SELECT product, issue_ts, known_ts, valid_ts, value FROM silver_region_hourly "
        f"WHERE region_id=? AND variable=? AND known_ts<=? AND product IN ({ph(len(fprods))})",
        [region, var, as_of, *fprods],
    ):
        rank = (C.PRODUCTS[r["product"]]["tier"], r["known_ts"])
        k = (r["issue_ts"], r["valid_ts"])
        if k not in fbest or rank > fbest[k][0]:
            fbest[k] = (rank, r["product"], r["known_ts"], r["value"])
    fdays = {}
    for (issue, ts), (_rank, _prod, known, val) in fbest.items():
        fdays.setdefault((issue, ist_date(ts)), []).append((val, known))
    latest = {}
    for (issue, d), items in fdays.items():
        if len(items) < C.MIN_HOURS_FULL_DAY:
            continue
        known = max(i[1] for i in items)
        lead = (date.fromisoformat(d) - (datetime.fromisoformat(issue) + timedelta(minutes=C.IST_OFFSET_MIN)).date()).days
        fl = []
        if datetime.fromisoformat(known) - datetime.fromisoformat(issue) > timedelta(hours=24):
            fl.append("LATE_ARRIVAL")
        cur = latest.get(d)
        if cur is None or issue > cur["issue_ts"]:
            latest[d] = {"date": d, "issue_ts": issue, "value": _agg_vals([i[0] for i in items], how),
                         "lead_days": lead, "known_ts": known, "flag": "|".join(fl) or "OK"}
    fc = [latest.get(d, {"date": d, "value": None}) for d in days]
    return actual, fc


def series(region: str, metric: str, start: str, end: str, as_of: str | None = None):
    regs = geo.regions()
    if region not in regs:
        raise KeyError(f"unknown region {region!r}")
    if not metric or metric.rsplit("_", 1)[0] not in C.VARIABLES:
        raise KeyError(f"unknown metric {metric!r}")
    start, end = _valid_iso_date(start), _valid_iso_date(end)
    if as_of:
        as_of = datetime.fromisoformat(as_of).isoformat(timespec="seconds")
    con = P.connect()
    try:
        days = []
        d = date.fromisoformat(start)
        stop = date.fromisoformat(end)
        while d <= stop and len(days) < 400:
            days.append(d.isoformat())
            d += timedelta(days=1)
        if as_of:
            actual, fc = _asof_series(con, region, metric, days, as_of)
            current = _rows(con, "SELECT date, value, product, known_ts, flag, n_hours, version_no "
                                 "FROM gold_actual_daily WHERE region_id=? AND metric=? AND date BETWEEN ? AND ? "
                                 "ORDER BY date", (region, metric, start, end))
            out = {"region": region, "metric": metric, "metric_info": metric_info(metric),
                   "start": start, "end": end, "as_of": as_of, "actual": actual, "forecast": fc, "current": current}
            return out
        actual = Q.region_daily(con, region, metric, start, end)
        fc = [{"date": ds, **(Q.latest_forecast(con, region, metric, ds) or {"value": None})} for ds in days]
        return {"region": region, "metric": metric, "metric_info": metric_info(metric),
                "start": start, "end": end, "as_of": None, "actual": actual, "forecast": fc}
    finally:
        con.close()


def vintages(region: str, metric: str, day: str, as_of: str | None = None):
    day = _valid_iso_date(day)
    con = P.connect()
    try:
        sql = ("SELECT issue_ts, lead_days, value, n_hours, known_ts, flag FROM gold_forecast_daily "
               "WHERE region_id=? AND metric=? AND date=? AND flag NOT LIKE '%PARTIAL_DAY%'")
        args = [region, metric, day]
        if as_of:
            sql += " AND known_ts<=?"
            args.append(datetime.fromisoformat(as_of).isoformat(timespec="seconds"))
        rows = _rows(con, sql + " ORDER BY issue_ts DESC", args)
        for r in rows:
            r["value"] = _round(r["value"], 3)
            r["latest"] = False
        # The latest-issued eligible run is the first row (ORDER BY issue_ts DESC)
        if rows:
            rows[0]["latest"] = True
        return {"region": region, "metric": metric, "date": day, "runs": rows,
                "latest_issue_ts": rows[0]["issue_ts"] if rows else None,
                "rule": "Every run is kept. The displayed 'latest forecast' is the most recently issued eligible run, "
                        "not the most recently arrived one; an as-of time ignores runs known after that time."}
    finally:
        con.close()


def hourly(region: str, variable: str, day: str, as_of: str | None = None):
    """Hourly (UTC) values for one region and one IST day, with the default forecast and as-of replay."""
    regs = geo.regions()
    if region not in regs:
        raise KeyError(f"unknown region {region!r}")
    if variable not in C.VARIABLES:
        raise KeyError(f"unknown variable {variable!r}")
    day = _valid_iso_date(day)
    if as_of:
        as_of = datetime.fromisoformat(as_of).isoformat(timespec="seconds")
    con = P.connect()
    try:
        out = Q.region_hourly(con, region, variable, day, as_of)
        out["variable_label"] = VAR_LABEL.get(variable, variable)
        return out
    finally:
        con.close()


def verification(metric: str = "temperature_2m_mean"):
    con = P.connect()
    try:
        rows = Q.verification(con, metric)
        if not rows:
            return {"metric": metric, "info": metric_info(metric), "by_region": [], "by_lead": []}
        for r in rows:
            r["bias"] = _round(r["bias"], 3)
            r["mae"] = _round(r["mae"], 3)
            r["rmse"] = _round(r["rmse"], 3)
        acc = {}
        for r in rows:
            if r["region"] not in C.STATES:
                continue
            a = acc.setdefault(r["lead_days"], {"n": 0, "bias": 0.0, "mae": 0.0, "se": 0.0})
            a["n"] += r["n"]
            a["bias"] += r["bias"] * r["n"]
            a["mae"] += r["mae"] * r["n"]
            a["se"] += r["rmse"] ** 2 * r["n"]
        by_lead = [{"lead_days": lead, "n": a["n"], "bias": _round(a["bias"] / a["n"], 3),
                    "mae": _round(a["mae"] / a["n"], 3),
                    "rmse": _round((a["se"] / a["n"]) ** 0.5, 3)}
                   for lead, a in sorted(acc.items()) if a["n"]]
        return {"metric": metric, "info": metric_info(metric), "by_region": rows, "by_lead": by_lead,
                "note": "Forecast-versus-reanalysis (ERA5) error over the state areas, excluding PARTIAL_DAY. "
                        "Both are model products: this measures agreement, not truth against weather stations."}
    finally:
        con.close()


def point(lat: float, lon: float, variable: str, valid_ts: str, kind: str = "actual", issue_ts: str | None = None):
    if variable not in C.VARIABLES:
        raise KeyError(f"unknown variable {variable!r}")
    ts = valid_ts.strip().replace(" ", "T")
    if len(ts) == 13:
        ts += ":00"
    try:
        datetime.fromisoformat(ts)
    except ValueError:
        raise ValueError("valid_ts must look like 2026-12-10T06:00 (UTC)")
    if kind not in ("actual", "forecast"):
        raise ValueError("kind must be 'actual' or 'forecast'")
    con = P.connect()
    try:
        if kind == "forecast" and not issue_ts:
            # latest run that covers the hour (uses the ix_sg_point index on the lower-left corner node)
            import math
            la0 = round(math.floor(lat / C.STEP) * C.STEP, 4)
            lo0 = round(math.floor(lon / C.STEP) * C.STEP, 4)
            r = con.execute("SELECT MAX(issue_ts) FROM silver_grid WHERE lat=? AND lon=? AND variable=? AND valid_ts=? "
                            "AND product='IFS025_RUN'", (la0, lo0, variable, ts)).fetchone()
            issue_ts = r[0] if r else None
        try:
            res = Q.point(con, lat, lon, variable, ts, kind, issue_ts)
        except LookupError as e:
            raise LookupError(str(e))
        rid = res.get("region")
        res["region_name"] = geo.regions().get(rid, {}).get("name") if rid else None
        res["variable_label"] = VAR_LABEL.get(variable, variable)
        res["kind"] = kind
        res["issue_ts"] = issue_ts
        res["value"] = _round(res["value"], 3)
        res["method"] = ("Bilinear interpolation of the four 0.25 deg grid nodes around the point "
                         "(nearest node is exact when the point sits on a node).")
        res["note"] = "Hourly values are UTC. Points outside the loaded grid return an error instead of extrapolating."
        return res
    finally:
        con.close()


def map_values(metric: str, day: str, as_of: str | None = None):
    day = _valid_iso_date(day)
    con = P.connect()
    try:
        if as_of:
            vals = P.build_actual(con, datetime.fromisoformat(as_of).isoformat(timespec="seconds"))
            rows = [{"region_id": rid, "value": _round(v[0], 3), "flag": v[4], "product": v[2], "known_ts": v[3]}
                    for (rid, d, m), v in vals.items() if m == metric and d == day]
            rows.sort(key=lambda r: r["region_id"])
        else:
            rows = _rows(con, "SELECT region_id, value, flag, product, known_ts, version_no FROM gold_actual_daily "
                              "WHERE metric=? AND date=? ORDER BY region_id", (metric, day))
            for r in rows:
                r["value"] = _round(r["value"], 3)
        nums = [r["value"] for r in rows if r["value"] is not None]
        return {"metric": metric, "info": metric_info(metric), "date": day, "as_of": as_of, "values": rows,
                "min": min(nums) if nums else None, "max": max(nums) if nums else None}
    finally:
        con.close()


def _flag_summary(rows, key="flag"):
    counts = {}
    for r in rows:
        for f in str(r.get(key) or "OK").split("|"):
            if f and f != "OK":
                counts[f] = counts.get(f, 0) + 1
    return [{"flag": k, "rows": v} for k, v in sorted(counts.items(), key=lambda x: (-x[1], x[0]))]


def analytics():
    con = P.connect()
    try:
        lo, hi = con.execute("SELECT MIN(date), MAX(date) FROM gold_actual_daily").fetchone()
        # Declared ERA5 window comes from the archived request; all statistics use full IST days
        # inside it (partial rows are excluded if present, matching the verification rule).
        win = {"start": lo, "end": hi}
        mf = C.SAMPLES_DIR / "manifest.jsonl"
        if mf.exists():
            for line in mf.read_text(encoding="utf-8-sig").splitlines():
                if line.strip():
                    m = json.loads(line)
                    if m.get("product") == "ERA5_FINAL" and m.get("start") and m.get("end"):
                        win = {"start": m["start"], "end": m["end"]}
        w_lo, w_hi = win["start"], win["end"]
        full_days = [r[0] for r in con.execute(
            "SELECT DISTINCT date FROM gold_actual_daily WHERE date BETWEEN ? AND ? "
            "AND flag NOT LIKE '%PARTIAL_DAY%' ORDER BY 1", (w_lo, w_hi))]
        f_lo, f_hi = (full_days[0], full_days[-1]) if full_days else (w_lo, w_hi)
        partial_days = [r[0] for r in con.execute(
            "SELECT DISTINCT date FROM gold_actual_daily WHERE date BETWEEN ? AND ? "
            "AND flag LIKE '%PARTIAL_DAY%' ORDER BY 1", (w_lo, w_hi))]
        IST = "datetime(valid_ts, '+330 minutes')"
        states = list(C.STATES)
        regs = geo.regions()
        districts = [rid for rid, r in regs.items() if r["level"] == "district"]

        # 1. District-wise average temperature (full IST days only)
        dist_t = []
        for rid in districts:
            rows = _rows(con, "SELECT date, value FROM gold_actual_daily WHERE region_id=? "
                              "AND metric='temperature_2m_mean' AND date BETWEEN ? AND ? "
                              "AND flag NOT LIKE '%PARTIAL_DAY%' ORDER BY date", (rid, f_lo, f_hi))
            if not rows:
                continue
            vals = [r["value"] for r in rows]
            w = max(rows, key=lambda r: r["value"])
            c = min(rows, key=lambda r: r["value"])
            dist_t.append({"region_id": rid, "name": regs[rid]["name"], "state": regs[rid]["state"],
                           "mean": _round(sum(vals) / len(vals), 2), "max": _round(w["value"], 2),
                           "max_date": w["date"], "min": _round(c["value"], 2), "min_date": c["date"],
                           "n_days": len(vals)})
        dist_t.sort(key=lambda x: -x["mean"])

        # 2. State-wise hourly (diurnal) temperature trend in IST hours
        diurnal = {"hours": list(range(24)), "series": {}, "unit": "degC"}
        for s in states:
            hs = {r["h"]: r["v"] for r in con.execute(
                f"SELECT CAST(strftime('%H', {IST}) AS INT) AS h, AVG(value) v "
                f"FROM silver_region_hourly WHERE product='ERA5_FINAL' AND region_id=? AND variable='temperature_2m' "
                f"AND date({IST}) BETWEEN ? AND ? GROUP BY h", (s, f_lo, f_hi))}
            if hs:
                diurnal["series"][s] = [_round(hs.get(h), 2) for h in range(24)]
        # state daily temperature series (trend)
        state_trend = {"dates": [], "series": {}}
        dates = [r[0] for r in con.execute("SELECT DISTINCT date FROM gold_actual_daily WHERE date BETWEEN ? AND ? "
                                           "ORDER BY date", (w_lo, w_hi))]
        state_trend["dates"] = dates
        for s in states:
            m = {r["date"]: r["value"] for r in con.execute(
                "SELECT date, value FROM gold_actual_daily WHERE region_id=? AND metric='temperature_2m_mean' "
                "AND date BETWEEN ? AND ?", (s, w_lo, w_hi))}
            state_trend["series"][s] = [_round(m.get(d), 2) for d in dates]

        # 3. Wind-speed comparison across states
        wind = []
        for s in states:
            def agg(var, how):
                r = con.execute("SELECT AVG(value), MAX(value) FROM gold_actual_daily WHERE region_id=? "
                                "AND metric=? AND date BETWEEN ? AND ? AND flag NOT LIKE '%PARTIAL_DAY%'",
                                (s, f"{var}_{how}", f_lo, f_hi)).fetchone()
                return r
            w10m, w10x = agg("wind_speed_10m", "mean")[0], agg("wind_speed_10m", "max")[1]
            w100m = agg("wind_speed_100m", "mean")[0]
            w100x = agg("wind_speed_100m", "max")[1]
            wind.append({"state_code": s, "state_name": regs[s]["name"],
                         "ws10_mean": _round(w10m, 2), "ws10_max": _round(w10x, 2),
                         "ws100_mean": _round(w100m, 2), "ws100_max": _round(w100x, 2)})

        # 4. Precipitation distribution
        precip_dist = []
        buckets = [("0 mm", 0, 0), ("0-1 mm", 0, 1), ("1-5 mm", 1, 5), ("5-10 mm", 5, 10),
                   ("10-25 mm", 10, 25), ("25+ mm", 25, 1e9)]
        bcount = {b[0]: 0 for b in buckets}
        for rid in districts:
            rows = _rows(con, "SELECT date, value FROM gold_actual_daily WHERE region_id=? "
                              "AND metric='precipitation_sum' AND date BETWEEN ? AND ? "
                              "AND flag NOT LIKE '%PARTIAL_DAY%' ORDER BY date", (rid, f_lo, f_hi))
            vals = [(r["date"], r["value"] or 0) for r in rows]
            for _, v in vals:
                for label, a, b in buckets:
                    if (a == 0 and b == 0 and v == 0) or (a == 0 and b > 0 and 0 < v <= b) or \
                            (a > 0 and a < v <= b) or (b == 1e9 and v > a):
                        bcount[label] += 1
                        break
            if vals:
                mx = max(vals, key=lambda x: x[1])
                precip_dist.append({"region_id": rid, "name": regs[rid]["name"], "state": regs[rid]["state"],
                                    "total_mm": _round(sum(v for _, v in vals), 2),
                                    "max_day_mm": _round(mx[1], 2), "max_date": mx[0],
                                    "wet_days": sum(1 for _, v in vals if v > 0.1), "n_days": len(vals)})
        precip_dist.sort(key=lambda x: -x["total_mm"])
        # hourly max precipitation across the period (areal mean) per state
        precip_peak = []
        for s in states:
            r = con.execute(f"SELECT MAX(value) FROM silver_region_hourly WHERE product='ERA5_FINAL' AND region_id=? "
                            f"AND variable='precipitation' AND date({IST}) BETWEEN ? AND ?", (s, f_lo, f_hi)).fetchone()
            precip_peak.append({"state_code": s, "state_name": regs[s]["name"],
                                "peak_hour_mm": _round(r[0], 2) if r else None})

        # 5. Solar radiation (GHI) patterns: daily energy from the hourly sums on full IST days
        ghi = []
        for s in states:
            hourly = _rows(con, f"SELECT date({IST}) d, value FROM silver_region_hourly WHERE product='ERA5_FINAL' "
                                f"AND region_id=? AND variable='shortwave_radiation' AND date({IST}) BETWEEN ? AND ? "
                                f"AND value IS NOT NULL ORDER BY valid_ts", (s, f_lo, f_hi))
            by_day = {}
            for r in hourly:
                by_day.setdefault(r["d"], []).append(r["value"])
            daily = [sum(v) / 1000 for v in by_day.values()]
            peak = max((v for vs in by_day.values() for v in vs), default=None)
            cc = [r["value"] for r in _rows(
                con, f"SELECT value FROM silver_region_hourly WHERE product='ERA5_FINAL' AND region_id=? "
                     f"AND variable='cloud_cover' AND date({IST}) BETWEEN ? AND ? AND value IS NOT NULL", (s, f_lo, f_hi))]
            ghi.append({"state_code": s, "state_name": regs[s]["name"],
                        "ghi_kwh_m2_day": _round(sum(daily) / len(daily), 2) if daily else None,
                        "peak_w_m2": _round(peak, 0) if peak is not None else None,
                        "mean_cloud_pct": _round(sum(cc) / len(cc), 1) if cc else None,
                        "n_days": len(daily)})

        # 6. Verification summary (temperature)
        ver = verification("temperature_2m_mean")

        # 7. GFS comparison (bundled cropped run)
        gfs = []
        try:
            from wx import gfs as G
            for r in G.compare(con):
                gfs.append({"region": r["region"], "name": regs.get(r["region"], {}).get("name", r["region"]),
                            "n": r["n"], "bias": _round(r["bias"], 2), "mae": _round(r["mae"], 2)})
        except Exception as e:  # sample missing/broken -> report the gap, do not fail the page
            gfs = [{"error": f"GFS sample not available: {e}"}]

        # 8. Example point query
        example_point = None
        try:
            pt = point(15.4909, 73.8278, "temperature_2m", "2026-12-10T06:00")
            example_point = {"lat": 15.4909, "lon": 73.8278, "place": "Panaji (Goa)", "valid_ts": "2026-12-10T06:00",
                             "value": pt["value"], "unit": pt["unit"], "region": pt["region_name"],
                             "product": pt["nodes"][0]["product"] if pt["nodes"] else None}
        except Exception:
            example_point = None

        return {
            "period": {"start": w_lo, "end": w_hi, "data_start": lo, "data_end": hi,
                       "full_start": f_lo, "full_end": f_hi, "full_days": len(full_days),
                       "partial_days": partial_days},
            "district_temperature": dist_t,
            "state_trend": state_trend,
            "diurnal": diurnal,
            "wind": wind,
            "precipitation": {"districts": precip_dist, "buckets": [{"label": k, "days": bcount[k]} for k, _, _ in buckets],
                              "state_peak_hour": precip_peak},
            "ghi": ghi,
            "verification": {"metric": ver["metric"], "by_lead": ver["by_lead"], "info": ver.get("info")},
            "gfs": gfs,
            "example_point": example_point,
            "definitions": [
                {"name": "district temperature", "how": "Mean of daily mean 2 m temperature over all seven full IST days in the declared window (7-13 Dec 2026), per district polygon (area-weighted)."},
                {"name": "state temperature trend", "how": "Daily mean 2 m temperature on all 7 declared IST days, area-weighted per state; each day has 24 valid hours."},
                {"name": "diurnal trend", "how": "Mean 2 m temperature by IST hour of day from ERA5_FINAL hourly regional means over the full IST days."},
                {"name": "forecast vs reanalysis error", "how": "Forecast minus ERA5 by lead day; bias, MAE, RMSE; PARTIAL_DAY rows excluded."},
                {"name": "wind comparison", "how": "Mean of daily means (10 m, 100 m) and highest daily maximum over the full IST days, per state."},
                {"name": "precipitation distribution", "how": "Daily totals per district and a histogram of district-days by rain amount over the full IST days."},
                {"name": "GHI patterns", "how": "Mean daily global horizontal irradiation = sum of hourly mean W/m2 / 1000 per full IST day, plus peak hour and mean cloud cover."},
            ],
        }
    finally:
        con.close()


def changes(limit: int = 200):
    con = P.connect()
    try:
        raw = _rows(con, "SELECT * FROM gold_change_log ORDER BY change_id DESC LIMIT ?",
                    (min(max(limit, 1), 2000),))
        out = []
        for r in raw:
            parts = str(r["key"]).split("|")
            if r["tbl"] == "forecast" and len(parts) >= 4:
                region_id, issue_ts, day, metric = parts[0], parts[1], parts[2], "|".join(parts[3:])
            elif len(parts) >= 3:
                region_id, issue_ts, day, metric = parts[0], None, parts[1], "|".join(parts[2:])
            else:
                region_id, issue_ts, day, metric = r["key"], None, None, None
            out.append({"change_id": r["change_id"], "run_id": r["run_id"], "tbl": r["tbl"],
                        "region_id": region_id, "issue_ts": issue_ts, "date": day, "metric": metric,
                        "change_type": r["change_type"], "old_value": _round(r["old_value"], 3),
                        "new_value": _round(r["new_value"], 3), "reason": r["reason"]})
        counts = {r["change_type"]: r["n"] for r in con.execute(
            "SELECT change_type, COUNT(*) n FROM gold_change_log GROUP BY change_type ORDER BY n DESC")}
        return {"changes": out, "counts": counts}
    finally:
        con.close()


def quality():
    con = P.connect()
    try:
        rows = _rows(con, "SELECT d.run_id, d.file_id, b.file_name, b.product, d.check_name, d.status, d.detail "
                          "FROM dq_result d LEFT JOIN bronze_file b USING(file_id) "
                          "ORDER BY CASE d.status WHEN 'FAIL' THEN 0 WHEN 'WARN' THEN 1 ELSE 2 END, d.check_name "
                          "LIMIT 400")
        return rows
    finally:
        con.close()


def runs():
    con = P.connect()
    try:
        out = []
        for r in con.execute("SELECT run_id, started_at, summary FROM pipeline_run ORDER BY started_at DESC"):
            try:
                summ = json.loads(r["summary"])
            except (TypeError, ValueError):
                summ = r["summary"]
            out.append({"run_id": r["run_id"], "started_at": r["started_at"], "summary": summ})
        return {"runs": out, "fingerprint": P.fingerprint(con)}
    finally:
        con.close()


def sources():
    con = P.connect()
    try:
        manifest = {}
        mf = C.SAMPLES_DIR / "manifest.jsonl"
        if mf.exists():
            for line in mf.read_text(encoding="utf-8-sig").splitlines():
                if line.strip():
                    m = json.loads(line)
                    manifest[m["file_name"]] = m
        files = _rows(con, "SELECT file_id, file_name, product, issue_ts, known_ts, fetch_ts, source, size_bytes, "
                           "status, error, loaded_at FROM bronze_file ORDER BY COALESCE(known_ts, fetch_ts), file_name")
        for f in files:
            m = manifest.get(f["file_name"], {})
            f["sha256"] = f.pop("file_id")
            f["sha256_short"] = f["sha256"][:16]
            f["model"] = m.get("model")
            f["synthetic"] = bool(m.get("synthetic"))
            f["manifest_known_ts"] = m.get("known_ts")
        regions = _regions_meta()
        return {**SOURCES, "files": files, "regions": regions,
                "boundary_summary": {"regions": len(regions),
                                     "states": [r["region_id"] for r in regions if r["level"] == "state"],
                                     "districts": len([r for r in regions if r["level"] == "district"])},
                "flag_rows": _flag_summary([{"flag": r["flag"]} for r in con.execute(
                    "SELECT DISTINCT flag FROM gold_actual_daily")])}
    finally:
        con.close()


def ask(question: str):
    return A.respond(question)
