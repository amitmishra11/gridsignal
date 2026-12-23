"""User-facing queries: region daily values, point values, forecast-vs-actual, as-of views."""
import math
from datetime import datetime, timedelta

from . import config as C, geo, pipeline as P


def region_daily(con, region, metric, start, end, as_of=None):
    """Observed (reanalysis) daily values with provenance. as_of recomputes what was known at that time."""
    if as_of:
        rows = [(d, v) for (r, d, m), v in P.build_actual(con, as_of).items() if r == region and m == metric and start <= d <= end]
        return [{"date": d, "value": v[0], "product": v[2], "known_ts": v[3], "flag": v[4], "n_hours": v[1]}
                for d, v in sorted(rows)]
    q = con.execute("SELECT date,value,product,known_ts,flag,n_hours,version_no FROM gold_actual_daily "
                    "WHERE region_id=? AND metric=? AND date BETWEEN ? AND ? ORDER BY date", (region, metric, start, end))
    return [dict(r) for r in q]


def latest_forecast(con, region, metric, date, as_of=None):
    """Forecast for `date` from the most recently *issued* run (not the most recently arrived) known at as_of."""
    if as_of:
        cands = [(k[1], v) for k, v in P.build_forecast(con, as_of).items()
                 if k[0] == region and k[2] == date and k[3] == metric and "PARTIAL_DAY" not in v[4]]
        if not cands:
            return None
        issue, v = max(cands)
        return {"issue_ts": issue, "value": v[0], "lead_days": v[1], "known_ts": v[3], "flag": v[4]}
    r = con.execute("SELECT issue_ts,value,lead_days,known_ts,flag FROM gold_forecast_daily WHERE region_id=? AND metric=? "
                    "AND date=? AND flag NOT LIKE '%PARTIAL_DAY%' ORDER BY issue_ts DESC LIMIT 1", (region, metric, date)).fetchone()
    return dict(r) if r else None


def verification(con, metric="temperature_2m_mean"):
    """Forecast error by lead day for each region: bias, MAE, RMSE, n."""
    q = con.execute(
        "SELECT f.region_id r, f.lead_days lead, f.value - a.value err FROM gold_forecast_daily f "
        "JOIN gold_actual_daily a ON a.region_id=f.region_id AND a.date=f.date AND a.metric=f.metric "
        "WHERE f.metric=? AND f.flag NOT LIKE '%PARTIAL_DAY%' AND a.flag NOT LIKE '%PARTIAL_DAY%'", (metric,))
    acc = {}
    for r in q:
        acc.setdefault((r["r"], r["lead"]), []).append(r["err"])
    out = []
    for (r, lead), e in sorted(acc.items()):
        n = len(e)
        out.append({"region": r, "lead_days": lead, "n": n, "bias": sum(e) / n,
                    "mae": sum(abs(x) for x in e) / n, "rmse": math.sqrt(sum(x * x for x in e) / n)})
    return out


def point(con, lat, lon, variable, valid_ts, kind="actual", issue_ts=None):
    """Bilinear interpolation of the 4 surrounding 0.25 deg nodes at one hour (UTC).
    Returns value + the nodes/weights/provenance used, or raises if the point is outside the loaded grid."""
    la0 = math.floor(lat / C.STEP) * C.STEP
    lo0 = math.floor(lon / C.STEP) * C.STEP
    corners = [(round(la0 + a * C.STEP, 4), round(lo0 + b * C.STEP, 4)) for a in (0, 1) for b in (0, 1)]
    fy = (lat - la0) / C.STEP
    fx = (lon - lo0) / C.STEP
    ws = [(1 - fy) * (1 - fx), (1 - fy) * fx, fy * (1 - fx), fy * fx]
    prods = [p for p, d in C.PRODUCTS.items() if d["kind"] == kind]
    tot, used = 0.0, []
    for (la, lo), w in zip(corners, ws):
        q = ("SELECT product, known_ts, value FROM silver_grid WHERE lat=? AND lon=? AND variable=? AND valid_ts=? "
             f"AND product IN ({','.join('?' * len(prods))})")
        args = [la, lo, variable, valid_ts] + prods
        if issue_ts:
            q += " AND issue_ts=?"
            args.append(issue_ts)
        rows = sorted(con.execute(q, args), key=lambda r: (C.PRODUCTS[r["product"]]["tier"], r["known_ts"]))
        if not rows:
            raise LookupError(f"point ({lat},{lon}) is outside the loaded grid or has no data at {valid_ts}")
        tot += w * rows[-1]["value"]
        used.append({"node": (la, lo), "weight": round(w, 4), "product": rows[-1]["product"], "known_ts": rows[-1]["known_ts"]})
    return {"value": tot, "region": geo.locate(lat, lon), "variable": variable, "valid_ts": valid_ts,
            "unit": C.VARIABLES[variable][0], "nodes": used}
