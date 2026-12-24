"""Runs both reproducibility demos in isolated temporary warehouses and returns structured steps.

Nothing in the main warehouses or the repository is changed; the temporary directory is removed
after the run, and the result is cached for the life of the server process.
"""
from __future__ import annotations

import csv
import json
import shutil
import tempfile
from pathlib import Path

from . import ROOT  # noqa: F401  (sets sys.path for psp / wx)

_CACHE: dict = {}
_RUNNING = {"power": False, "weather": False}


def _summ(raw):
    if not raw:
        return None
    try:
        return json.loads(raw)
    except (TypeError, ValueError):
        return raw


def _busy(product: str):
    if _RUNNING[product]:
        raise RuntimeError("The demo is already running. Wait for it to finish.")
    _RUNNING[product] = True


def _release(product: str):
    _RUNNING[product] = False


# --------------------------------------------------------------------------- GridPulse
def _power_correction(dest: Path):
    """Synthetic re-publication of the 18-Nov report (same values as psp.demo, written to temp)."""
    import openpyxl
    from psp import config as PC
    from psp.parsers import _sheet_rows
    src = PC.SAMPLES_DIR / "raw" / "18.11.25_NLDC_PSP_285.xls"
    rows = _sheet_rows(src)
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "MOP_E"
    for r in rows:
        out = list(r)
        if "Maharashtra" in out:
            out[out.index("524.7")] = "531.2"
        if "Tripura" in out:
            out[-1] = "0.35"
        ws.append([float(c) if c.replace(".", "", 1).replace("-", "", 1).isdigit() and c != "" else c for c in out])
    wb.save(dest)


def run_power_demo() -> dict:
    if "power" in _CACHE:
        return _CACHE["power"]
    _busy("power")
    from psp import config as PC, pipeline as PP

    tmp = Path(tempfile.mkdtemp(prefix="gridsignal-power-demo-"))
    old_bronze = PC.BRONZE_DIR
    try:
        PC.BRONZE_DIR = tmp / "bronze"
        inbox = tmp / "inbox"
        (inbox / "raw").mkdir(parents=True)
        with open(PC.SAMPLES_DIR / "manifest.csv", newline="", encoding="utf-8-sig") as f:
            manifest = {r["file_name"]: r for r in csv.DictReader(f)}
        all_rows = list(manifest.values())

        def write_manifest(rows):
            with open(inbox / "manifest.csv", "w", newline="", encoding="utf-8") as f:
                w = csv.DictWriter(f, fieldnames=list(all_rows[0].keys()))
                w.writeheader()
                w.writerows(rows)

        def stage(names):
            for n in names:
                src = PC.SAMPLES_DIR / "raw" / n
                if src.exists():
                    shutil.copy2(src, inbox / "raw" / n)

        def stats_of(s):
            return {k: s[k] for k in ("files_seen", "files_new", "files_skipped", "files_failed",
                                      "gold_inserted", "gold_updated", "gold_rows", "fingerprint")}

        def change_rows(con, where="1=1"):
            out = []
            for r in con.execute(f"SELECT * FROM gold_change_log WHERE change_type!='INSERT' AND {where} "
                                 "ORDER BY change_id DESC LIMIT 12"):
                out.append({"state_code": r["state_code"], "data_date": r["data_date"],
                            "change_type": r["change_type"], "old": _summ(r["old_value"]),
                            "new": _summ(r["new_value"]), "reason": r["reason"]})
            return out

        db = tmp / "power.db"
        steps = []

        # Stage 1: first delivery - 21/23 Nov absent, 20-Nov XLS absent (PDF only), one corrupt file
        first = [n for n in manifest if n[:2] in ("17", "18", "19", "20", "22")
                 and not n.startswith("20.11.25_NLDC_PSP_467")]
        stage(first)
        (inbox / "raw" / "19.11.25_NLDC_PSP_BAD.xls").write_bytes(b"not an excel file")
        write_manifest([manifest[n] for n in first])
        s1 = PP.run(inbox, db)
        con = PP.connect(db)
        fp1 = s1["fingerprint"]
        missing = [r[0] for r in con.execute(
            "SELECT DISTINCT data_date FROM gold_state_daily WHERE quality_flag='MISSING' ORDER BY 1")]
        quarantined = [{"file_name": r["file_name"], "error": r["error"]} for r in con.execute(
            "SELECT file_name, error FROM bronze_file WHERE status='FAILED'")]
        fallback = [{"state_code": r["state_code"], "data_date": r["data_date"], "quality_flag": r["quality_flag"],
                     "source_type": r["source_type"]} for r in con.execute(
            "SELECT state_code, data_date, quality_flag, source_type FROM gold_state_daily "
            "WHERE quality_flag LIKE '%FALLBACK_PDF%' ORDER BY 1,2")]
        steps.append({
            "step": 1, "key": "first_run", "badge": "First run",
            "title": "Late files absent, 20-Nov XLS absent, one corrupt file",
            "detail": "21 and 23 Nov are not published yet, the 20-Nov XLS is missing (PDF only) and one file is corrupt. "
                      "The run still completes: missing state-days appear as MISSING, the corrupt file is quarantined "
                      "and retried on later runs, and other files are unaffected.",
            "stats": stats_of(s1),
            "facts": {"missing_dates": missing, "quarantined": quarantined, "pdf_fallback_rows": len(fallback),
                      "pdf_fallback_examples": fallback[:4]},
        })

        # Stage 2: rerun on identical input
        s2 = PP.run(inbox, db)
        dup = con.execute("SELECT COUNT(*) FROM (SELECT 1 FROM gold_state_daily GROUP BY state_code, data_date "
                          "HAVING COUNT(*) > 1)").fetchone()[0]
        steps.append({
            "step": 2, "key": "rerun", "badge": "Rerun",
            "title": "Rerun with identical input (idempotency)",
            "detail": "Files are keyed by SHA-256, so already-loaded files are skipped. Gold is rebuilt deterministically: "
                      "no new rows, no updates, no duplicate keys, identical fingerprint.",
            "stats": stats_of(s2),
            "facts": {"fingerprint_unchanged": s2["fingerprint"] == fp1, "duplicate_keys": dup,
                      "bronze_files": con.execute("SELECT COUNT(*) FROM bronze_file").fetchone()[0]},
        })

        # Stage 3: late files arrive
        stage(list(manifest))
        write_manifest(all_rows)
        s3 = PP.run(inbox, db)
        late_rows = [{"data_date": r["data_date"], "state_code": r["state_code"], "quality_flag": r["quality_flag"],
                      "version_no": r["version_no"], "energy_met_mu": r["energy_met_mu"]} for r in con.execute(
            "SELECT data_date, state_code, quality_flag, version_no, energy_met_mu FROM gold_state_daily "
            "WHERE quality_flag LIKE '%LATE_ARRIVAL%' ORDER BY data_date, state_code")]
        upgrades = [{"state_code": r["state_code"], "data_date": r["data_date"], "old": _summ(r["old_value"]),
                     "new": _summ(r["new_value"]), "reason": r["reason"]} for r in con.execute(
            "SELECT state_code, data_date, old_value, new_value, reason FROM gold_change_log "
            "WHERE change_type IN ('LATE_ARRIVAL','SOURCE_UPGRADE') ORDER BY change_id").fetchall()[:12]]
        steps.append({
            "step": 3, "key": "late_files", "badge": "Late arrivals",
            "title": "21 & 23 Nov arrive weeks late; the 20-Nov XLS upgrades the PDF fallback",
            "detail": "A file published more than 2 days after its data date is flagged LATE_ARRIVAL. The 20-Nov day "
                      "first served from the PDF is upgraded to the XLS (higher precision) and its version number increases, "
                      "so the previous value stays traceable in silver and the change log.",
            "stats": stats_of(s3),
            "facts": {"late_rows": late_rows, "upgrades": upgrades,
                      "change_count": len(change_rows(con, "change_type IN ('LATE_ARRIVAL','SOURCE_UPGRADE')"))},
        })

        # Stage 4: correction
        corr = tmp / "18.11.25_NLDC_PSP_corrected.xlsx"
        _power_correction(corr)
        shutil.copy2(corr, inbox / "raw" / corr.name)
        rows4 = all_rows + [{"file_name": corr.name, "source": "GRID_INDIA", "report_type": "GRIDINDIA_PSP_XLS",
                             "publish_ts_ist": "2025-11-25T12:00:00", "source_url": "synthetic-correction", "api_id": ""}]
        write_manifest(rows4)
        s4 = PP.run(inbox, db)
        corr_changes = change_rows(con, "change_type='CORRECTION'")
        mh = con.execute("SELECT state_code, data_date, energy_met_mu, energy_shortage_mu, energy_required_mu, "
                         "quality_flag, version_no, source_type FROM gold_state_daily "
                         "WHERE state_code='MH' AND data_date='2025-11-18'").fetchone()
        tr = con.execute("SELECT state_code, data_date, energy_met_mu, energy_shortage_mu, energy_required_mu, "
                         "quality_flag, version_no, source_type FROM gold_state_daily "
                         "WHERE state_code='TR' AND data_date='2025-11-18'").fetchone()
        lineage = [{"file_name": r["file_name"], "report_type": r["report_type"], "publish_ts": r["publish_ts"],
                    "precision_dp": r["precision_dp"], "energy_met_mu": r["energy_met_mu"],
                    "energy_shortage_mu": r["energy_shortage_mu"]} for r in con.execute(
            "SELECT b.file_name, s.report_type, s.publish_ts, s.precision_dp, s.energy_met_mu, s.energy_shortage_mu "
            "FROM silver_state_energy s JOIN bronze_file b USING(file_id) "
            "WHERE s.state_code='MH' AND s.data_date='2025-11-18' ORDER BY s.publish_ts, s.report_type")]
        steps.append({
            "step": 4, "key": "correction", "badge": "Correction",
            "title": "A revised 18-Nov report supersedes the original (synthetic values)",
            "detail": "A later publication of the same report type wins by the source-priority rule. The gold row is "
                      "flagged REVISED, its version number increases and both old and new values stay in silver and the "
                      "change log. The revised file is synthetic (no real revision occurred in the window).",
            "stats": stats_of(s4),
            "facts": {"corrected_rows": len(corr_changes), "changes": corr_changes[:4],
                      "maharashtra_18_nov": dict(mh) if mh else None,
                      "tripura_18_nov": dict(tr) if tr else None, "lineage_mh_18_nov": lineage, "synthetic": True},
        })

        # Stage 5: rerun after correction
        s5 = PP.run(inbox, db)
        steps.append({
            "step": 5, "key": "rerun_after", "badge": "Rerun again",
            "title": "Rerun after the correction (still idempotent)",
            "detail": "Nothing new is loaded and the gold fingerprint is unchanged.",
            "stats": stats_of(s5),
            "facts": {"fingerprint_unchanged": s5["fingerprint"] == s4["fingerprint"]},
        })
        out = {
            "product": "GridPulse", "scope": "5 states x 7 days = 35 state-days, 14 source files (XLS + PDF)",
            "steps": steps, "synthetic_note": "The corrected 18-Nov file is synthetic and labelled as such.",
            "runtime_note": "Ran on a fresh temporary warehouse; your main warehouse is untouched.",
        }
        con.close()
        _CACHE["power"] = out
        return out
    finally:
        PC.BRONZE_DIR = old_bronze
        shutil.rmtree(tmp, ignore_errors=True)
        _release("power")


# --------------------------------------------------------------------------- SkyGrid
def run_weather_demo() -> dict:
    if "weather" in _CACHE:
        return _CACHE["weather"]
    _busy("weather")
    from wx import config as WC, demo as WD, pipeline as WP, query as WQ

    tmp = Path(tempfile.mkdtemp(prefix="gridsignal-weather-demo-"))
    old_bronze = WC.BRONZE_DIR
    try:
        WC.BRONZE_DIR = tmp / "bronze"
        inbox, db = tmp / "inbox", tmp / "weather.db"
        runs = [f"ifs025_run_2026-12-{d:02d}T0000.json.gz" for d in range(5, 14)]
        for n in runs:
            if n != "ifs025_run_2026-12-12T0000.json.gz":
                WD._add(inbox, n)
        WD.make_prelim(tmp / "prelim.json.gz")
        WD._add(inbox, "era5_prelim_2026-12-07_2026-12-13.json.gz", src=tmp / "prelim.json.gz",
                 meta={"product": "ERA5_PRELIM", "known_ts": "2026-12-14T06:00:00",
                       "fetch_ts": "2026-12-14T06:00:00", "source": "synthetic preliminary snapshot"})
        WD._add(inbox, "ifs025_run_2026-12-06T0000.CORRUPT.json.gz", payload=b"not a gzip file",
                 meta={"product": "IFS025_RUN", "issue_ts": "2026-12-06T00:00:00",
                       "known_ts": "2026-12-06T09:00:00", "fetch_ts": "2026-12-06T09:00:00"})

        def stats_of(s):
            return {k: v for k, v in s.items() if k not in ("run_id", "fingerprint")} | {"fingerprint": s.get("fingerprint")}

        def tr_temp(con):
            return [{"date": r["date"], "value": r["value"], "product": r["product"], "flag": r["flag"],
                     "version_no": r["version_no"]} for r in con.execute(
                "SELECT date, value, product, flag, version_no FROM gold_actual_daily WHERE region_id='TR' "
                "AND metric='temperature_2m_mean' ORDER BY date")]

        steps = []
        s1 = WP.run(inbox, db)
        con = WP.connect(db)
        fp1 = s1["fingerprint"]
        quarantined = [{"file_name": r["file_name"], "error": r["error"]} for r in con.execute(
            "SELECT file_name, error FROM bronze_file WHERE status='FAILED'")]
        f14 = WQ.latest_forecast(con, "TR", "temperature_2m_mean", "2026-12-14")
        steps.append({
            "step": 1, "key": "first_run", "badge": "First run",
            "title": "Eight forecast runs, preliminary ERA5, one corrupt file",
            "detail": "The 12-12 run is missing, ERA5 is only a preliminary snapshot and one run file is corrupt. "
                      "The corrupt file is quarantined, actual rows are flagged PRELIMINARY, and the run completes.",
            "stats": stats_of(s1),
            "facts": {"quarantined": quarantined, "tr_temperature": tr_temp(con),
                      "forecast_tr_14_dec": ({k: f14[k] for k in ("issue_ts", "value", "lead_days")} if f14 else None)},
        })

        s2 = WP.run(inbox, db)
        dup = con.execute("SELECT COUNT(*) FROM (SELECT 1 FROM gold_actual_daily GROUP BY region_id, date, metric "
                          "HAVING COUNT(*) > 1)").fetchone()[0]
        dupf = con.execute("SELECT COUNT(*) FROM (SELECT 1 FROM gold_forecast_daily GROUP BY region_id, issue_ts, date, "
                           "metric HAVING COUNT(*) > 1)").fetchone()[0]
        steps.append({
            "step": 2, "key": "rerun", "badge": "Rerun",
            "title": "Rerun with identical input (idempotency)",
            "detail": "Files are keyed by SHA-256 and skipped. Gold is upserted by primary key and rewritten only on change, "
                      "so the fingerprint is identical and there are no duplicate keys.",
            "stats": stats_of(s2),
            "facts": {"fingerprint_unchanged": s2["fingerprint"] == fp1, "duplicate_actual_keys": dup,
                      "duplicate_forecast_keys": dupf},
        })

        # Stage 3: the 12-12 run arrives 32 h late, after the newer 12-13 run
        WD._add(inbox, "ifs025_run_2026-12-12T0000.json.gz", meta={"known_ts": "2026-12-13T08:00:00"})
        s3 = WP.run(inbox, db)
        late_n = con.execute("SELECT COUNT(*) FROM gold_forecast_daily WHERE issue_ts='2026-12-12T00:00:00' "
                             "AND flag LIKE '%LATE%'").fetchone()[0]
        f14_after = WQ.latest_forecast(con, "TR", "temperature_2m_mean", "2026-12-14")
        asof_f = WQ.latest_forecast(con, "TR", "temperature_2m_mean", "2026-12-14", as_of="2026-12-12T12:00:00")
        steps.append({
            "step": 3, "key": "late_run", "badge": "Late run",
            "title": "The 12-12 run arrives after the newer 12-13 run",
            "detail": "The late run is stored separately and flagged LATE_ARRIVAL. It does not displace the newer run in "
                      "'latest forecast', and the as-of view at 12-12 12:00 still sees only the 12-11 run.",
            "stats": stats_of(s3),
            "facts": {"late_rows": late_n,
                      "latest_forecast_tr_14_dec": ({k: f14_after[k] for k in ("issue_ts", "value", "lead_days")}
                                                    if f14_after else None),
                      "as_of_2026_12_12_best_run_tr_14_dec": asof_f["issue_ts"] if asof_f else None},
        })

        # Stage 4: final ERA5 replaces the preliminary snapshot
        pre_value = con.execute("SELECT value FROM gold_actual_daily WHERE region_id='TR' AND date='2026-12-10' "
                                "AND metric='temperature_2m_mean'").fetchone()[0]
        WD._add(inbox, "era5_2026-12-07_2026-12-13.json.gz")
        s4 = WP.run(inbox, db)
        fin = con.execute("SELECT value, product, flag, version_no FROM gold_actual_daily WHERE region_id='TR' "
                          "AND date='2026-12-10' AND metric='temperature_2m_mean'").fetchone()
        asof_old = WQ.region_daily(con, "TR", "temperature_2m_mean", "2026-12-10", "2026-12-10",
                                   as_of="2026-12-15T00:00:00")
        corr = [{"metric": r["key"].split("|")[-1], "old": r["old_value"], "new": r["new_value"], "reason": r["reason"]}
                for r in con.execute("SELECT key, old_value, new_value, reason FROM gold_change_log "
                                     "WHERE change_type='CORRECTION' AND key LIKE 'TR|2026-12-10|%' "
                                     "ORDER BY change_id LIMIT 4")]
        steps.append({
            "step": 4, "key": "correction", "badge": "Correction",
            "title": "Final ERA5 replaces the preliminary snapshot",
            "detail": "When final ERA5 arrives after a preliminary snapshot, gold rows are replaced (PRELIMINARY to REVISED), "
                      "the version number increases, and the value change is logged as CORRECTION. The as-of view before "
                      "the final arrived still returns the preliminary value. The preliminary snapshot is synthetic.",
            "stats": stats_of(s4),
            "facts": {"tr_10_dec_before": pre_value, "tr_10_dec_after": dict(fin) if fin else None,
                      "as_of_2026_12_15_value": asof_old[0]["value"] if asof_old else None,
                      "corrections": corr},
        })

        s5 = WP.run(inbox, db)
        steps.append({
            "step": 5, "key": "rerun_after", "badge": "Rerun again",
            "title": "Rerun after the correction (still idempotent)",
            "detail": "Nothing new is loaded and the gold fingerprint is unchanged.",
            "stats": stats_of(s5),
            "facts": {"fingerprint_unchanged": s5["fingerprint"] == s4["fingerprint"]},
        })
        out = {
            "product": "SkyGrid", "scope": "4 states, 21 districts, 7 days, 7 variables, 9 forecast runs",
            "steps": steps,
            "synthetic_note": "The preliminary ERA5 snapshot is synthetic (final +0.8 degC, rain x1.3, wind x1.05).",
            "runtime_note": "Ran on a fresh temporary warehouse; your main warehouse is untouched.",
        }
        con.close()
        _CACHE["weather"] = out
        return out
    finally:
        WC.BRONZE_DIR = old_bronze
        shutil.rmtree(tmp, ignore_errors=True)
        _release("weather")
