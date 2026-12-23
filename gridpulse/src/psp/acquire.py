"""Automated acquisition from Grid-India (the samples in data/samples were fetched this way).

Discovered (undocumented) JSON API used by the grid-india.in front end:
  POST https://webapi.grid-india.in/api/v1/file
       {"_source":"GRDW","_type":"DAILY_PSP_REPORT","_year":"2025","_month":"11"}
  files are served from https://webcdn.grid-india.in/<FilePath>
The endpoint ignores the year filter, so we filter by the dd.mm.yy prefix of the title.
Run: python -m psp acquire --out data/incoming
"""
import csv
import json
import re
import urllib.request
from datetime import date, datetime
from pathlib import Path

API = "https://webapi.grid-india.in/api/v1/file"
CDN = "https://webcdn.grid-india.in/"


def _post(payload: dict) -> list:
    req = urllib.request.Request(API, json.dumps(payload).encode(), {"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=60) as r:
        return json.load(r)["retData"]


def acquire(out: Path, start: date, end: date):
    out = Path(out)
    (out / "raw").mkdir(parents=True, exist_ok=True)
    months = {(d.year, d.month) for d in (start, end)}
    rows = []
    for y, m in sorted(months):
        for it in _post({"_source": "GRDW", "_type": "DAILY_PSP_REPORT", "_year": str(y), "_month": f"{m:02d}"}):
            mt = re.match(r"(\d{2})\.(\d{2})\.(\d{2})", it["Title_"])
            if not mt:
                continue
            d = datetime.strptime("".join(mt.groups()), "%d%m%y").date()
            if start <= d <= end:
                rows.append(it)
    manifest = out / "manifest.csv"
    new = not manifest.exists()
    with open(manifest, "a", newline="", encoding="utf-8") as mf:
        w = csv.writer(mf)
        if new:
            w.writerow(["file_name", "source", "report_type", "publish_ts_ist", "source_url", "api_id"])
        for it in rows:
            name = Path(it["FilePath"]).name
            target = out / "raw" / name
            if target.exists():
                continue  # already downloaded
            urllib.request.urlretrieve(CDN + it["FilePath"], target)
            rtype = "GRIDINDIA_PSP_XLS" if name.endswith("xls") else "GRIDINDIA_PSP_PDF"
            ts = datetime.strptime(it["ModifiedOn"], "%d-%m-%Y %H:%M").isoformat()
            w.writerow([name, "GRID_INDIA", rtype, ts, CDN + it["FilePath"], it["Id"]])
    return len(rows)
