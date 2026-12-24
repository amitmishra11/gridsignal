"""Reproducible demo: rerun without duplicates, late files, a failed file, and a correction.

Uses an isolated warehouse (warehouse/demo/) and a staged inbox built from data/samples.
Run:  python -m psp demo
"""
import csv
import json
import shutil
import sqlite3
from pathlib import Path

from . import config as C
from . import pipeline as P
from .parsers import _sheet_rows

DEMO = C.ROOT / "warehouse" / "demo"
INBOX = DEMO / "inbox"
CORR = C.ROOT / "data" / "corrections" / "18.11.25_NLDC_PSP_corrected.xlsx"


def make_correction(dest=None):
    """Re-publication of the 18-Nov report with revised values (synthetic, clearly labelled).

    Written to the isolated demo folder by default, never over the bundled sample data.
    """
    import openpyxl
    src = C.SAMPLES_DIR / "raw" / "18.11.25_NLDC_PSP_285.xls"
    rows = _sheet_rows(src)
    wb = openpyxl.Workbook(); ws = wb.active; ws.title = "MOP_E"
    for r in rows:
        out = list(r)
        if "Maharashtra" in out:      # energy met 524.7 -> 531.2
            out[out.index("524.7")] = "531.2"
        if "Tripura" in out:          # energy shortage 0.0 -> 0.35
            out[-1] = "0.35"
        ws.append([float(c) if c.replace(".", "", 1).replace("-", "", 1).isdigit() and c != "" else c for c in out])
    dest = Path(dest) if dest else DEMO / CORR.name
    dest.parent.mkdir(parents=True, exist_ok=True)
    wb.save(dest)
    return dest


def stage(names, manifest_all):
    (INBOX / "raw").mkdir(parents=True, exist_ok=True)
    rows = []
    for n in names:
        src = C.SAMPLES_DIR / "raw" / n
        if src.exists():
            shutil.copy2(src, INBOX / "raw" / n)
        rows.append(manifest_all[n])
    return rows


def write_manifest(rows):
    with open(INBOX / "manifest.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        w.writeheader(); w.writerows(rows)


def show(title, stats, con):
    print(f"\n=== {title} ===")
    print({k: stats[k] for k in ("files_seen", "files_new", "files_skipped", "files_failed", "gold_inserted", "gold_updated", "gold_rows", "fingerprint")})
    for r in con.execute("SELECT state_code,data_date,energy_met_mu,energy_shortage_mu,source_type,quality_flag,version_no FROM gold_state_daily "
                         "WHERE state_code IN ('MH','TR') AND data_date IN ('2025-11-18','2025-11-20','2025-11-21','2025-11-23') ORDER BY 1,2"):
        print("  ", tuple(r))


def main():
    shutil.rmtree(DEMO, ignore_errors=True)
    C.BRONZE_DIR = DEMO / "bronze_files"; P.C.BRONZE_DIR = C.BRONZE_DIR
    db = DEMO / "power.db"
    manifest = {r["file_name"]: r for r in csv.DictReader(open(C.SAMPLES_DIR / "manifest.csv", encoding="utf-8-sig"))}
    corr = make_correction()

    # Stage 1: first delivery. 21 & 23 Nov are not yet published, the 20-Nov XLS is missing (PDF only),
    # and one file is corrupt.
    first = [n for n in manifest if n[:2] in ("17", "18", "19", "20", "22") and not n.startswith("20.11.25_NLDC_PSP_467")]
    rows = stage(first, manifest)
    (INBOX / "raw" / "19.11.25_NLDC_PSP_BAD.xls").write_bytes(b"not an excel file")
    write_manifest(rows)
    s = P.run(INBOX, db); con = P.connect(db)
    show("1. First run (late files absent, 20-Nov XLS absent, one corrupt file)", s, con)
    print("  quarantined:", [tuple(r) for r in con.execute("SELECT file_name,error FROM bronze_file WHERE status='FAILED'")])
    print("  completeness gaps:", [tuple(r) for r in con.execute("SELECT DISTINCT data_date FROM gold_state_daily WHERE quality_flag='MISSING' ORDER BY 1")])
    fp1 = s["fingerprint"]

    # Stage 2: rerun on identical input -> nothing new, identical gold, no duplicates.
    s = P.run(INBOX, db)
    show("2. Rerun, identical input (idempotency)", s, con)
    dup = con.execute("SELECT COUNT(*) FROM (SELECT state_code,data_date FROM gold_state_daily GROUP BY 1,2 HAVING COUNT(*)>1)").fetchone()[0]
    print(f"  fingerprint unchanged: {s['fingerprint'] == fp1}; duplicate gold keys: {dup}; bronze files: "
          f"{con.execute('SELECT COUNT(*) FROM bronze_file').fetchone()[0]}")

    # Stage 3: late files arrive (21/23 Nov published 29-Dec; XLS for 20-Nov).
    rows = stage(list(manifest), manifest)
    write_manifest(rows)
    s = P.run(INBOX, db)
    show("3. Late files arrive (21 & 23 Nov published ~5 weeks later; 20-Nov XLS upgrades the PDF fallback)", s, con)

    # Stage 4: correction.
    shutil.copy2(corr, INBOX / "raw" / corr.name)
    rows.append({"file_name": corr.name, "source": "GRID_INDIA", "report_type": "GRIDINDIA_PSP_XLS", "publish_ts_ist": "2025-11-25T12:00:00",
                 "source_url": "synthetic-correction", "api_id": ""})
    write_manifest(rows)
    s = P.run(INBOX, db)
    show("4. Correction: revised 18-Nov XLS published 25-Nov (synthetic values)", s, con)

    # Stage 5: rerun again.
    fp4 = s["fingerprint"]
    s = P.run(INBOX, db)
    show("5. Rerun after correction (still idempotent)", s, con)
    print("  fingerprint unchanged:", s["fingerprint"] == fp4)

    print("\n=== Gold change log (audit trail, excluding first-time inserts) ===")
    for r in con.execute("SELECT run_id,state_code,data_date,change_type,old_value,new_value,reason FROM gold_change_log WHERE change_type!='INSERT' ORDER BY change_id"):
        o, n = json.loads(r["old_value"]), json.loads(r["new_value"])
        print(f"   run {r['run_id']} {r['state_code']} {r['data_date']} {r['change_type']:<14} met {o['energy_met_mu']} -> {n['energy_met_mu']}, "
              f"shortage {o['energy_shortage_mu']} -> {n['energy_shortage_mu']}  [{r['reason']}]")
    print("\n=== Lineage of one corrected value: silver candidates for MH 2025-11-18 ===")
    for r in con.execute("SELECT b.file_name,s.report_type,s.publish_ts,s.energy_met_mu,s.precision_dp FROM silver_state_energy s JOIN bronze_file b USING(file_id) "
                         "WHERE s.state_code='MH' AND s.data_date='2025-11-18' ORDER BY s.publish_ts"):
        print("  ", tuple(r))
    con.close()
