"""Live acquisition from Open-Meteo (ERA5 archive + ECMWF IFS 0.25 single runs).

Writes one gzip-JSON file per product/run into data/samples/raw plus a row in manifest.jsonl.
Network is only needed here; the pipeline itself works offline from the bundled samples."""
import gzip
import json
import subprocess
import time
import urllib.request
from datetime import datetime, timedelta, timezone

from . import config as C, geo

ARCHIVE = "https://archive-api.open-meteo.com/v1/archive"
SINGLE = "https://single-runs-api.open-meteo.com/v1/forecast"
CHUNK = 48  # locations per call (verified to work on the free tier)


def _get(url):
    try:
        with urllib.request.urlopen(url, timeout=90) as r:
            return json.load(r)
    except Exception:  # e.g. local TLS trust-store problems -> curl fallback
        p = subprocess.run(["curl", "-sL", "--max-time", "120", url], capture_output=True)
        return json.loads(p.stdout.decode("utf-8"))


def _fetch(base, extra):
    nodes = geo.nodes()
    out = []
    vars_ = ",".join(C.VARIABLES)
    for i in range(0, len(nodes), CHUNK):
        part = nodes[i:i + CHUNK]
        q = (f"latitude={','.join(str(a) for a, _ in part)}&longitude={','.join(str(b) for _, b in part)}"
             f"&hourly={vars_}&timezone=UTC&cell_selection=nearest&{extra}")
        for attempt in range(4):
            r = _get(f"{base}?{q}")
            if isinstance(r, list):
                break
            time.sleep(15 * (attempt + 1))  # rate limit / transient error
        else:
            raise RuntimeError(f"Open-Meteo error: {str(r)[:200]}")
        out.extend(r)
    return out


def _save(name, meta, responses):
    raw = C.SAMPLES_DIR / "raw"
    raw.mkdir(parents=True, exist_ok=True)
    with gzip.open(raw / name, "wt", encoding="utf-8", compresslevel=9) as f:
        json.dump({"meta": meta, "responses": responses}, f, separators=(",", ":"))
    man = C.SAMPLES_DIR / "manifest.jsonl"
    lines = []
    if man.exists():
        lines = [l for l in man.read_text(encoding="utf-8-sig").splitlines()
                 if l.strip() and json.loads(l).get("file_name") != name]
    lines.append(json.dumps({"file_name": name, **meta}))
    man.write_text("\n".join(lines) + "\n", encoding="utf-8")


def era5_window_utc(start, end):
    """UTC hour bounds for IST civil dates start..end (e.g. 2026-12-07..2026-12-13 -> 6 Dec 19:00..13 Dec 18:00).

    A daily value uses the 24 hourly records assigned to one IST day by the pipeline (00:30-23:30 IST labels).
    The archive API takes UTC dates, so fetch one extra UTC day on each side and trim to these bounds."""
    s, e = datetime.fromisoformat(start), datetime.fromisoformat(end)
    first = s - timedelta(minutes=C.IST_OFFSET_MIN) + timedelta(minutes=30)
    last = first + timedelta(days=(e - s).days, hours=23)
    return first.strftime("%Y-%m-%dT%H:%M"), last.strftime("%Y-%m-%dT%H:%M")


def _trim_hourly(res, first, last):
    kept = 0
    for r in res:
        h = r["hourly"]
        idx = [i for i, t in enumerate(h["time"]) if first <= t <= last]
        for k in h:
            h[k] = [h[k][i] for i in idx]
        kept = len(idx)
    return kept


def fetch_era5(start, end, product="ERA5_FINAL"):
    """Fetch ERA5 for the IST civil dates start..end, trimmed to exact IST day boundaries (24 h per day)."""
    now = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S")
    first, last = era5_window_utc(start, end)
    res = _fetch(ARCHIVE, f"start_date={first[:10]}&end_date={last[:10]}&models=era5")
    hours = _trim_hourly(res, first, last)
    want = (datetime.fromisoformat(last) - datetime.fromisoformat(first)).total_seconds() / 3600 + 1
    if hours != int(want):
        raise RuntimeError(f"ERA5 window {first}..{last}: expected {int(want)} hours, got {hours}")
    _save(f"era5_{start}_{end}.json.gz", {
        "product": product, "issue_ts": None, "fetch_ts": now, "start": start, "end": end,
        "window_utc_start": first, "window_utc_end": last, "hours": hours,
        "source": ARCHIVE, "model": "era5"}, res)


def fetch_run(run_utc, days=4, model="ecmwf_ifs025"):
    now = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S")
    res = _fetch(SINGLE, f"run={run_utc}&models={model}&forecast_days={days}")
    _save(f"ifs025_run_{run_utc.replace(':', '')}.json.gz", {
        "product": "IFS025_RUN", "issue_ts": run_utc + ":00", "fetch_ts": now, "start": None, "end": None,
        "source": SINGLE, "model": model, "forecast_days": days}, res)


def main(era5, runs):
    if era5:
        fetch_era5(*era5)
    d = datetime.fromisoformat(runs[0]) if runs else None
    while runs and d <= datetime.fromisoformat(runs[1]):
        fetch_run(d.strftime("%Y-%m-%dT%H:%M"))
        d += timedelta(days=1)

