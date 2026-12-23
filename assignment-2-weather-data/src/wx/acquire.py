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
    with open(C.SAMPLES_DIR / "manifest.jsonl", "a", encoding="utf-8") as f:
        f.write(json.dumps({"file_name": name, **meta}) + "\n")


def fetch_era5(start, end, product="ERA5_FINAL"):
    now = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S")
    res = _fetch(ARCHIVE, f"start_date={start}&end_date={end}&models=era5")
    _save(f"era5_{start}_{end}.json.gz", {
        "product": product, "issue_ts": None, "fetch_ts": now, "start": start, "end": end,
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

