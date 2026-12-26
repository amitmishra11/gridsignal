"""Reproducible reliability scenario: python -m wx demo  (uses an isolated warehouse/demo)."""
import gzip
import json
import shutil
from . import config as C, pipeline as P, query as Q

DEMO = C.WAREHOUSE / "demo"
RAW = C.SAMPLES_DIR / "raw"


def _manifest(name):
    for l in (C.SAMPLES_DIR / "manifest.jsonl").read_text(encoding="utf-8-sig").splitlines():
        m = json.loads(l)
        if m["file_name"] == name:
            return m


def _add(inbox, name, meta=None, src=None, payload=None):
    (inbox / "raw").mkdir(parents=True, exist_ok=True)
    if payload is not None:
        (inbox / "raw" / name).write_bytes(payload)
    else:
        shutil.copy2(src or RAW / name, inbox / "raw" / name)
    m = {**(_manifest(name) or {}), **(meta or {}), "file_name": name}
    with open(inbox / "manifest.jsonl", "a", encoding="utf-8") as f:
        f.write(json.dumps(m) + "\n")


def make_prelim(dest):
    """Synthetic preliminary ERA5 test fixture (NOT a captured preliminary ERA5 publication):
    final values perturbed (+0.8 C, rain x1.3, wind x1.05) to exercise correction handling.
    The real final file later replaces it in the demo."""
    with gzip.open(RAW / "era5_2026-12-07_2026-12-13.json.gz", "rt", encoding="utf-8") as f:
        doc = json.load(f)
    for r in doc["responses"]:
        h = r["hourly"]
        h["temperature_2m"] = [None if x is None else round(x + 0.8, 2) for x in h["temperature_2m"]]
        h["precipitation"] = [None if x is None else round(x * 1.3, 2) for x in h["precipitation"]]
        h["wind_speed_10m"] = [None if x is None else round(x * 1.05, 1) for x in h["wind_speed_10m"]]
    doc["meta"].update(product="ERA5_PRELIM", known_ts="2026-12-14T06:00:00", synthetic=True)
    dest.write_bytes(gzip.compress(json.dumps(doc, separators=(",", ":")).encode()))


def show(con, title, st):
    print(f"\n=== {title} ===")
    print({k: v for k, v in st.items() if k != "run_id"})
    for r in con.execute("SELECT date,value,product,flag,version_no FROM gold_actual_daily WHERE region_id='TR' "
                         "AND metric='temperature_2m_mean' ORDER BY date"):
        print("  TR mean temp", tuple(r))


def main():
    if DEMO.exists():
        shutil.rmtree(DEMO)
    C.BRONZE_DIR = DEMO / "bronze"
    inbox, db = DEMO / "inbox", DEMO / "weather.db"
    runs = [f"ifs025_run_2026-12-{d:02d}T0000.json.gz" for d in range(4, 14)]
    for n in runs:
        if n != "ifs025_run_2026-12-12T0000.json.gz":
            _add(inbox, n)
    make_prelim(DEMO / "prelim.json.gz")
    _add(inbox, "era5_prelim_2026-12-07_2026-12-13.json.gz", src=DEMO / "prelim.json.gz",
         meta={"product": "ERA5_PRELIM", "known_ts": "2026-12-14T06:00:00", "fetch_ts": "2026-12-14T06:00:00",
               "source": "synthetic preliminary snapshot"})
    _add(inbox, "ifs025_run_2026-12-06T0000.CORRUPT.json.gz", payload=b"not a gzip file",
         meta={"product": "IFS025_RUN", "issue_ts": "2026-12-06T00:00:00", "known_ts": "2026-12-06T09:00:00",
               "fetch_ts": "2026-12-06T09:00:00"})
    st = P.run(inbox, db)
    con = P.connect(db)
    print("NOTE: synthetic test fixture - no real preliminary ERA5 publication is processed.")
    show(con, "1. First run: 9 forecast runs (12-12 missing), SYNTHETIC preliminary ERA5 fixture, one corrupt file", st)
    print("  quarantined:", [tuple(r) for r in con.execute("SELECT file_name,error FROM bronze_file WHERE status='FAILED'")])
    fc = Q.latest_forecast(con, "TR", "temperature_2m_mean", "2026-12-14")
    print("  forecast for TR 14-Dec comes from run", fc["issue_ts"], "lead", fc["lead_days"])

    st = P.run(inbox, db)
    show(con, "2. Rerun with identical input (idempotency)", st)
    dup = con.execute("SELECT COUNT(*) FROM (SELECT 1 FROM gold_actual_daily GROUP BY region_id,date,metric HAVING COUNT(*)>1)").fetchone()[0]
    print("  duplicate gold keys:", dup)

    # the 12-12 run is delivered 32 h late, i.e. after the newer 12-13 run is already in the warehouse
    _add(inbox, "ifs025_run_2026-12-12T0000.json.gz", meta={"known_ts": "2026-12-13T08:00:00"})
    st = P.run(inbox, db)
    print("\n=== 3. Late forecast run (issued 12-12, delivered after 12-13 run) ===")
    print({k: v for k, v in st.items() if k != "run_id"})
    fc = Q.latest_forecast(con, "TR", "temperature_2m_mean", "2026-12-14")
    print("  latest-issued forecast for TR 14-Dec still from run", fc["issue_ts"], "(not the last-arrived run)")
    n = con.execute("SELECT COUNT(*) FROM gold_forecast_daily WHERE issue_ts='2026-12-12T00:00:00'").fetchone()[0]
    late = con.execute("SELECT COUNT(*) FROM gold_forecast_daily WHERE issue_ts='2026-12-12T00:00:00' AND flag LIKE '%LATE%'").fetchone()[0]
    print(f"  12-12 run stored: {n} gold rows, {late} flagged LATE_ARRIVAL; 12-12 now counted in verification")
    asof = Q.latest_forecast(con, "TR", "temperature_2m_mean", "2026-12-14", as_of="2026-12-12T12:00:00")
    print("  as-of 2026-12-12T12:00 the best known forecast was from run", asof["issue_ts"])

    shutil.copy2(RAW / "era5_2026-12-07_2026-12-13.json.gz", inbox / "raw" / "era5_2026-12-07_2026-12-13.json.gz")
    _add(inbox, "era5_2026-12-07_2026-12-13.json.gz")
    st = P.run(inbox, db)
    show(con, "4. Correction test: final ERA5 (known 12-19) replaces the SYNTHETIC preliminary fixture", st)
    print("  change log (TR, 10-Dec; value-changing):")
    for r in con.execute("SELECT key,old_value,new_value,reason FROM gold_change_log WHERE change_type='CORRECTION' AND key LIKE 'TR|2026-12-10|%' ORDER BY change_id LIMIT 4"):
        print(f"    {r['key']}: {r['old_value']:.3f} -> {r['new_value']:.3f}  [{r['reason']}]")
    print("  as-of 2026-12-15 the value was:", Q.region_daily(con, "TR", "temperature_2m_mean", "2026-12-10", "2026-12-10", as_of="2026-12-15T00:00:00")[0]["value"],
          "| now:", Q.region_daily(con, "TR", "temperature_2m_mean", "2026-12-10", "2026-12-10")[0]["value"])

    st = P.run(inbox, db)
    show(con, "5. Rerun after correction (idempotent)", st)
    print("\n=== Forecast skill (mean temp), after all events ===")
    for v in Q.verification(con):
        if v["region"] in C.STATES:
            print(f"  {v['region']} lead {v['lead_days']}d n={v['n']} bias {v['bias']:+.2f} MAE {v['mae']:.2f} RMSE {v['rmse']:.2f}")

