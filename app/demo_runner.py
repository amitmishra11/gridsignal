"""Runs the SkyGrid reproducibility demo in an isolated temporary warehouse and returns structured steps.

Nothing in the main warehouse or the repository is changed; the temporary directory is removed
after the run, and the result is cached for the life of the server process.
"""
from __future__ import annotations

import shutil
import tempfile
from pathlib import Path

from . import ROOT  # noqa: F401  (sets sys.path for wx)

_CACHE: dict = {}
_RUNNING = {"weather": False}


def _busy(product: str):
    if _RUNNING[product]:
        raise RuntimeError("The demo is already running. Wait for it to finish.")
    _RUNNING[product] = True


def _release(product: str):
    _RUNNING[product] = False


def run_weather_demo() -> dict:
    if "weather" in _CACHE:
        return _CACHE["weather"]
    _busy("weather")
    from wx import config as WC, demo as WD, pipeline as WP, query as WQ

    tmp = Path(tempfile.mkdtemp(prefix="skygrid-weather-demo-"))
    old_bronze = WC.BRONZE_DIR
    try:
        WC.BRONZE_DIR = tmp / "bronze"
        inbox, db = tmp / "inbox", tmp / "weather.db"
        runs = [f"ifs025_run_2026-12-{d:02d}T0000.json.gz" for d in range(4, 14)]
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
            "title": "Nine forecast runs, synthetic preliminary ERA5, one corrupt file",
            "detail": "The 12-12 run is missing, ERA5 is a synthetic preliminary test fixture and one run file is corrupt. "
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
            "title": "Final ERA5 replaces the synthetic preliminary fixture",
            "detail": "Correction-handling test: the preliminary snapshot is a synthetic fixture (final values perturbed), not a real preliminary ERA5 publication. "
                      "When the final ERA5 file arrives, gold rows are replaced (PRELIMINARY to REVISED), the version number increases, "
                      "and the value change is logged as CORRECTION. The as-of view before the final arrived still returns the fixture value.",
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
            "product": "SkyGrid", "scope": "4 states, 50 districts, 7 days, 7 variables, 10 forecast runs",
            "steps": steps,
            "synthetic_note": "Synthetic test fixture, not real preliminary ERA5 processing: the preliminary snapshot is generated by perturbing the final file (temperature +0.8 degC, rain x1.3, wind x1.05).",
            "runtime_note": "Ran on a fresh temporary warehouse; your main warehouse is untouched.",
        }
        con.close()
        _CACHE["weather"] = out
        return out
    finally:
        WC.BRONZE_DIR = old_bronze
        shutil.rmtree(tmp, ignore_errors=True)
        _release("weather")
