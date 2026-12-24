"""GFS (NOAA, GRIB2) as a second forecast provider.

Downloads only the needed GRIB2 messages from the public AWS bucket (byte ranges from the .idx file),
decodes them with cfgrib/xarray, derives wind speed/direction from u/v and area-weights the 0.25 deg grid onto the
same regions as everything else (GFS 0.25 deg shares the lattice of the ECMWF/ERA5 nodes used here).

Needs: cfgrib, eccodes, xarray (see requirements-gfs.txt). The pipeline itself does not need them; the cropped
result of one run is bundled in data/samples/gfs so the comparison works offline."""
import json
import math
import subprocess
from datetime import datetime, timedelta
from pathlib import Path

import numpy as np

from . import config as C, geo

BASE = "https://noaa-gfs-bdp-pds.s3.amazonaws.com/gfs.{d}/{h}/atmos/gfs.t{h}z.pgrb2.0p25.f{f:03d}"
WANTED = ["TMP:2 m above ground", "DPT:2 m above ground", "UGRD:10 m above ground", "VGRD:10 m above ground",
          "UGRD:100 m above ground", "VGRD:100 m above ground"]
SAMPLE = C.SAMPLES_DIR / "gfs" / "gfs_cropped.json"
BBOX = (68.0, 6.0, 98.0, 38.0)  # lon_w, lat_s, lon_e, lat_n (India)


def _curl(args):
    return subprocess.run(["curl", "-sL", "--max-time", "300", *args], capture_output=True).stdout


def wind(u, v):
    """Speed (same unit as u/v) and meteorological direction (degrees the wind blows from)."""
    return math.hypot(u, v), (math.degrees(math.atan2(-u, -v)) + 360) % 360


def download(run_utc, lead_hours, out_dir):
    """Fetch the wanted messages of one run/lead into one GRIB2 file; returns its path."""
    run = datetime.fromisoformat(run_utc)
    url = BASE.format(d=run.strftime("%Y%m%d"), h=run.strftime("%H"), f=lead_hours)
    idx = _curl([url + ".idx"]).decode().splitlines()
    ents = [l.split(":") for l in idx]
    ranges = []
    for i, e in enumerate(ents):
        if f"{e[3]}:{e[4]}" in WANTED:
            start = int(e[1])
            end = int(ents[i + 1][1]) - 1 if i + 1 < len(ents) else ""
            ranges.append(f"{start}-{end}")
    out = Path(out_dir) / f"gfs_{run.strftime('%Y%m%dT%H')}_f{lead_hours:03d}.grib2"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_bytes(_curl(["-H", f"Range: bytes={','.join(ranges)}", url]) if len(ranges) == 1 else
                    b"".join(_curl(["-H", f"Range: bytes={r}", url]) for r in ranges))
    return out


def read_grib(path):
    """-> {short_name+level: 2-D array}, lats, lons (cropped to BBOX)."""
    import xarray as xr
    fields, lats, lons = {}, None, None
    for key, filt in (("2t", {"shortName": "2t"}), ("2d", {"shortName": "2d"}), ("10u", {"shortName": "10u"}),
                      ("10v", {"shortName": "10v"}), ("100u", {"shortName": "u", "level": 100}),
                      ("100v", {"shortName": "v", "level": 100})):
        ds = xr.open_dataset(path, engine="cfgrib", backend_kwargs={"filter_by_keys": filt, "indexpath": ""})
        name = next(iter(ds.data_vars))
        da = ds[name].sel(longitude=slice(BBOX[0], BBOX[2]), latitude=slice(BBOX[3], BBOX[1]))
        fields[key] = da.values
        lats, lons = da.latitude.values, da.longitude.values
    return fields, lats, lons


def region_values(fields, lats, lons):
    """Area-weighted regional means (temperature/dewpoint in degC; wind speed km/h from u/v components)."""
    li = {round(float(a), 2): i for i, a in enumerate(lats)}
    lj = {round(float(b), 2): j for j, b in enumerate(lons)}
    out = {}
    for rid, w in geo.weights().items():
        acc = {k: 0.0 for k in ("t2m", "d2m", "ws10", "ws100")}
        for (lat, lon), wt in w.items():
            i, j = li[round(lat, 2)], lj[round(lon, 2)]
            acc["t2m"] += wt * (fields["2t"][i, j] - 273.15)
            acc["d2m"] += wt * (fields["2d"][i, j] - 273.15)
            acc["ws10"] += wt * wind(fields["10u"][i, j], fields["10v"][i, j])[0] * 3.6
            acc["ws100"] += wt * wind(fields["100u"][i, j], fields["100v"][i, j])[0] * 3.6
        out[rid] = {k: round(float(v), 3) for k, v in acc.items()}
    return out


def build_sample(run_utc, leads, raw_dir):
    """Download + decode several leads and store the small regional result next to the other samples."""
    res = {"model": "NOAA GFS 0.25", "run": run_utc, "valid": {}}
    for f in leads:
        fields, lats, lons = read_grib(download(run_utc, f, raw_dir))
        valid = (datetime.fromisoformat(run_utc) + timedelta(hours=f)).strftime("%Y-%m-%dT%H:%M")
        res["valid"][valid] = region_values(fields, lats, lons)
    SAMPLE.parent.mkdir(parents=True, exist_ok=True)
    SAMPLE.write_text(json.dumps(res, separators=(",", ":")), encoding="utf-8")
    return SAMPLE


def compare(con, regions=None):
    """GFS vs ERA5 hourly temperature MAE per region at the bundled valid times (forecast-vs-reanalysis)."""
    g = json.loads(SAMPLE.read_text(encoding="utf-8"))
    out = []
    for rid in regions or C.STATES:
        errs = []
        for vt, regs in g["valid"].items():
            r = con.execute("SELECT value FROM silver_region_hourly WHERE product='ERA5_FINAL' AND region_id=? "
                            "AND variable='temperature_2m' AND valid_ts=?", (rid, vt + ":00")).fetchone() or \
                con.execute("SELECT value FROM silver_region_hourly WHERE product='ERA5_FINAL' AND region_id=? "
                            "AND variable='temperature_2m' AND valid_ts=?", (rid, vt)).fetchone()
            if r:
                errs.append(regs[rid]["t2m"] - r[0])
        if errs:
            out.append({"region": rid, "n": len(errs), "bias": float(np.mean(errs)), "mae": float(np.mean(np.abs(errs)))})
    return out
