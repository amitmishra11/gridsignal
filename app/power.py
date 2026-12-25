"""Read-side service for GridPulse: gold queries, analytics, lineage, provenance and Q&A."""
from __future__ import annotations

import json
import statistics
from datetime import date, datetime, timedelta

from . import ROOT  # noqa: F401  (sets sys.path for psp / wx)
from psp import agent as A, config as C, pipeline as P

PRODUCT = "GridPulse"
DERIVED_RULE = ("energy_required_mu = energy_met_mu + energy_shortage_mu; "
                "shortfall_pct = 100 * energy_shortage_mu / energy_required_mu")
PRIORITY_RULE = ("XLS/XLSX beats PDF (2-decimal vs 1-decimal precision); within the same report type the "
                 "latest publish time wins (this is how a correction supersedes the original); ties break on file name.")

SOURCES = {
    "primary": {
        "name": "Grid-India Daily PSP report - XLS",
        "publisher": "Grid Controller of India (Grid-India) / NLDC",
        "report": "Daily Power Supply Position Report, section C 'Power Supply Position in States'",
        "url": "https://webcdn.grid-india.in/files/grdw/... (listed by the site API https://webapi.grid-india.in/api/v1/file)",
        "used_for": "Primary source of the seven published state columns (2-decimal MU/MW).",
        "reporting_date": "Data date D (report dated D+1 describes 'previous day' D).",
        "publication_date": "Usually D+1 morning; some files are re-published weeks later under a new month folder.",
        "units": "MU (million units = GWh) for energy, MW for demand; 'OD/UD' over-drawal/under-drawal in MU.",
        "status": "Official SCADA/RLDC-reported figure; no preliminary/final marker is published.",
        "gaps": "Unrestricted demand is not published; energy required is derived (met + shortage) and is a lower bound.",
        "automation": "POST https://webapi.grid-india.in/api/v1/file returns file titles/paths; download from webcdn.grid-india.in. `python -m psp acquire` automates this.",
    },
    "fallback": {
        "name": "Grid-India Daily PSP report - PDF",
        "publisher": "Grid-India / NLDC",
        "report": "Same daily report, PDF rendering",
        "url": "https://webcdn.grid-india.in/files/grdw/...",
        "used_for": "Fallback when the XLS is absent or unreadable, and a cross-check of the XLS values.",
        "reporting_date": "Same data date semantics as the XLS.",
        "publication_date": "Published with the XLS; occasionally later.",
        "units": "MU, MW - rounded to 1 decimal.",
        "status": "Official, lower precision than the XLS.",
        "gaps": "PDF rounds to 0.1 MU; text layout changes would need parser updates (the parser validates headers and fails loudly).",
        "automation": "Same discovery API; choose titles ending in .pdf.",
    },
    "rejected": [
        {"name": "CEA / NPP portals", "reason": "CEA endpoints returned 404 at build time; NPP only exposes generation, not state demand."},
        {"name": "Monthly PSP", "reason": "PDF only and too coarse for daily reliability work."},
    ],
    "mapping": [
        {"source_column": "Maximum Demand Met During the Day", "column": "max_demand_met_mw", "unit": "MW"},
        {"source_column": "Shortage during maximum demand", "column": "shortage_at_max_demand_mw", "unit": "MW"},
        {"source_column": "Energy Met", "column": "energy_met_mu", "unit": "MU"},
        {"source_column": "Drawal Schedule", "column": "drawal_schedule_mu", "unit": "MU"},
        {"source_column": "OD / UD", "column": "od_ud_mu", "unit": "MU"},
        {"source_column": "Max OD", "column": "max_od_mw", "unit": "MW"},
        {"source_column": "Energy Shortage", "column": "energy_shortage_mu", "unit": "MU"},
        {"source_column": "(derived) Energy Met + Energy Shortage", "column": "energy_required_mu", "unit": "MU"},
    ],
    "quirks": [
        "A report dated D+1 describes data date D ('report for the previous day').",
        "Some files were re-uploaded weeks later (21 and 23 Nov were published 2025-12-29) - a genuine late-arrival case, flagged LATE_ARRIVAL.",
        "The PDF rounds to one decimal; XLS and PDF differing by more than 0.06 MU raise SOURCE_DISAGREE.",
        "Section layout can vary; the parser validates headers and fails loudly instead of guessing.",
        "The 18-Nov correction in the reliability demo is synthetic and labelled as such (no real revision occurred in the window).",
        "In the bundled window, Energy Shortage (MU) and Shortage during maximum demand (MW) are 0.0 for all five states on all 7 days (checked against the XLS and PDF rows); energy required therefore equals energy met and is a lower bound on true demand.",
    ],
}


def ensure() -> bool:
    """Build the power warehouse from bundled samples when it is missing."""
    if not C.DB_PATH.exists():
        P.run(C.SAMPLES_DIR, C.DB_PATH)
        return True
    return False


def _round(x, n=3):
    return None if x is None else round(float(x), n)


def _rows(con, sql, args=()):
    return [dict(r) for r in con.execute(sql, args)]


def _summ(raw):
    if not raw:
        return None
    try:
        return json.loads(raw)
    except (TypeError, ValueError):
        return raw


def _change(row):
    return {
        "change_id": row["change_id"], "run_id": row["run_id"], "state_code": row["state_code"],
        "data_date": row["data_date"], "change_type": row["change_type"],
        "old": _summ(row["old_value"]), "new": _summ(row["new_value"]),
        "reason": row["reason"], "changed_at": row["changed_at"],
    }


def _gold_row(r):
    out = dict(r)
    out["flags"] = str(r["quality_flag"] or "OK").split("|")
    for k in ("energy_met_mu", "energy_shortage_mu", "energy_required_mu", "shortfall_pct",
              "max_demand_met_mw", "shortage_at_max_demand_mw", "load_factor"):
        out[k] = _round(out[k])
    return out


def _run(row):
    return dict(row) if row else None


def meta():
    con = P.connect()
    try:
        states = _rows(con, "SELECT state_code, state_name, COUNT(*) days, MIN(data_date) first_date, "
                            "MAX(data_date) last_date, "
                            "SUM(CASE WHEN quality_flag='MISSING' THEN 1 ELSE 0 END) missing_days, "
                            "SUM(CASE WHEN quality_flag!='OK' AND quality_flag!='MISSING' THEN 1 ELSE 0 END) flagged_days "
                            "FROM gold_state_daily GROUP BY state_code, state_name ORDER BY state_name")
        dates = []
        d = C.WINDOW_START
        while d <= C.WINDOW_END:
            dates.append(d.isoformat())
            d += timedelta(days=1)
        runs = _rows(con, "SELECT * FROM pipeline_run ORDER BY started_at DESC, run_id DESC")
        files = _rows(con, "SELECT report_type, status, COUNT(*) n FROM bronze_file GROUP BY 1,2 ORDER BY 1,2")
        versions = _rows(con, "SELECT version_no, COUNT(*) n FROM gold_state_daily GROUP BY version_no ORDER BY 1")
        counts = {
            "gold_rows": len(_rows(con, "SELECT 1 FROM gold_state_daily")),
            "expected_rows": len(states) * len(dates),
            "missing_rows": sum(s["missing_days"] or 0 for s in states),
            "flagged_rows": sum(s["flagged_days"] or 0 for s in states),
            "files": len(_rows(con, "SELECT 1 FROM bronze_file")),
            "files_failed": con.execute("SELECT COUNT(*) FROM bronze_file WHERE status='FAILED'").fetchone()[0],
            "bronze_records": con.execute("SELECT COUNT(*) FROM bronze_record").fetchone()[0],
            "silver_rows": con.execute("SELECT COUNT(*) FROM silver_state_energy").fetchone()[0],
            "silver_invalid": con.execute("SELECT COUNT(*) FROM silver_state_energy WHERE is_valid=0").fetchone()[0],
            "change_rows": con.execute("SELECT COUNT(*) FROM gold_change_log WHERE change_type!='INSERT'").fetchone()[0],
        }
        return {
            "product": PRODUCT, "title": "State-level power data from Grid-India daily PSP reports",
            "states": states, "dates": dates, "window_start": dates[0], "window_end": dates[-1],
            "counts": counts, "files": files, "versions": versions,
            "runs": runs, "last_run": runs[0] if runs else None,
            "fingerprint": P.gold_fingerprint(con),
            "derived_rule": DERIVED_RULE, "priority_rule": PRIORITY_RULE,
            "sources": SOURCES,
        }
    finally:
        con.close()


def daily(state: str | None = None):
    con = P.connect()
    try:
        sql = "SELECT * FROM gold_state_daily"
        args: tuple = ()
        if state:
            sql += " WHERE state_code=?"
            args = (state.upper(),)
        return [_gold_row(r) for r in con.execute(sql + " ORDER BY data_date, state_code", args)]
    finally:
        con.close()


def summary():
    con = P.connect()
    try:
        rows = _rows(con, "SELECT state_code, state_name, COUNT(*) days, COUNT(energy_met_mu) days_with_data, "
                          "SUM(energy_required_mu) energy_required_mu, SUM(energy_met_mu) energy_met_mu, "
                          "SUM(energy_shortage_mu) energy_shortage_mu, AVG(energy_required_mu) avg_required_mu, "
                          "MAX(max_demand_met_mw) peak_demand_mw, AVG(shortfall_pct) avg_shortfall_pct, "
                          "MAX(shortfall_pct) max_shortfall_pct, AVG(load_factor) avg_load_factor, "
                          "SUM(CASE WHEN quality_flag!='OK' AND quality_flag!='MISSING' THEN 1 ELSE 0 END) flagged_days, "
                          "SUM(CASE WHEN quality_flag='MISSING' THEN 1 ELSE 0 END) missing_days "
                          "FROM gold_state_daily GROUP BY state_code, state_name ORDER BY energy_met_mu DESC")
        total = sum(r["energy_required_mu"] or 0 for r in rows) or 1
        for r in rows:
            for k in ("energy_required_mu", "energy_met_mu", "energy_shortage_mu", "avg_required_mu",
                      "peak_demand_mw", "avg_shortfall_pct", "max_shortfall_pct", "avg_load_factor"):
                r[k] = _round(r[k])
            r["share_pct"] = _round(100 * (r["energy_required_mu"] or 0) / total, 1)
        return rows
    finally:
        con.close()


def analytics():
    con = P.connect()
    try:
        rows = [dict(r) for r in con.execute("SELECT * FROM gold_state_daily ORDER BY data_date, state_code")]
        dates = sorted({r["data_date"] for r in rows})
        states = list(C.STATES.items())
        ranking = []
        for code, name in states:
            rs = [r for r in rows if r["state_code"] == code]
            valid = [r for r in rs if r["energy_required_mu"] is not None]
            total_req = sum(r["energy_required_mu"] for r in valid)
            total_met = sum(r["energy_met_mu"] for r in valid)
            total_short = sum(r["energy_shortage_mu"] for r in valid)
            pcts = [r["shortfall_pct"] or 0 for r in valid]
            worst = max(valid, key=lambda r: (r["shortfall_pct"] or 0, r["energy_required_mu"] or 0)) if valid else None
            lfs = [r["load_factor"] for r in valid if r["load_factor"] is not None]
            ranking.append({
                "state_code": code, "state_name": name,
                "days_total": len(rs), "days_with_data": len(valid),
                "total_required_mu": _round(total_req, 2), "total_energy_met_mu": _round(total_met, 2),
                "total_shortfall_mu": _round(total_short, 2),
                "avg_required_mu": _round(total_req / len(valid), 2) if valid else None,
                "avg_shortfall_mu": _round(total_short / len(valid), 4) if valid else None,
                "avg_shortfall_pct": _round(sum(pcts) / len(pcts), 4) if pcts else None,
                "max_shortfall_pct": _round(max(pcts), 4) if pcts else None,
                "days_with_shortfall": sum(1 for r in valid if (r["energy_shortage_mu"] or 0) > 0),
                "peak_demand_mw": _round(max((r["max_demand_met_mw"] or 0) for r in valid), 1) if valid else None,
                "avg_load_factor": _round(sum(lfs) / len(lfs), 3) if lfs else None,
                "worst_day": ({"date": worst["data_date"], "shortfall_pct": _round(worst["shortfall_pct"], 4),
                               "shortage_mu": _round(worst["energy_shortage_mu"], 3)} if worst else None),
            })
        ranking.sort(key=lambda r: (-(r["avg_shortfall_mu"] or 0), r["state_name"]))
        total_all = sum(r["total_required_mu"] or 0 for r in ranking) or 1
        for r in ranking:
            r["share_pct"] = _round(100 * (r["total_required_mu"] or 0) / total_all, 1)
            r["shortfall_share_pct"] = _round(100 * (r["total_shortfall_mu"] or 0) /
                                              (r["total_required_mu"] or 1), 4)

        # Daily comparison series (per state, aligned to dates)
        series = []
        for code, name in states:
            by = {r["data_date"]: r for r in rows if r["state_code"] == code}
            series.append({
                "state_code": code, "state_name": name,
                "required_mu": [_round((by.get(d) or {}).get("energy_required_mu"), 2) for d in dates],
                "met_mu": [_round((by.get(d) or {}).get("energy_met_mu"), 2) for d in dates],
                "shortage_mu": [_round((by.get(d) or {}).get("energy_shortage_mu"), 3) for d in dates],
                "shortfall_pct": [_round((by.get(d) or {}).get("shortfall_pct"), 4) for d in dates],
                "quality_flag": [(by.get(d) or {}).get("quality_flag") for d in dates],
            })

        # Unusual days: reported shortfall, quality flags, missing rows
        unusual = []
        tightest = []
        for code, name in states:
            rs = [r for r in rows if r["state_code"] == code]
            valid = [r for r in rs if r["energy_required_mu"] is not None]
            for r in rs:
                flags = str(r["quality_flag"] or "OK").split("|")
                if (r["energy_shortage_mu"] or 0) > 0:
                    unusual.append({"date": r["data_date"], "state_code": code, "state_name": name,
                                    "kind": "SHORTFALL", "label": "Supply below demand",
                                    "detail": f"{r['energy_shortage_mu']} MU reported shortage ({r['shortfall_pct']}% of requirement)",
                                    "quality_flag": r["quality_flag"]})
                elif r["quality_flag"] == "MISSING":
                    unusual.append({"date": r["data_date"], "state_code": code, "state_name": name,
                                    "kind": "MISSING", "label": "No valid report",
                                    "detail": r["quality_notes"] or "missing", "quality_flag": r["quality_flag"]})
                elif any(f != "OK" for f in flags):
                    unusual.append({"date": r["data_date"], "state_code": code, "state_name": name,
                                    "kind": "QUALITY", "label": r["quality_flag"],
                                    "detail": r["quality_notes"] or "see quality flag",
                                    "quality_flag": r["quality_flag"]})
            if valid:
                t = max(valid, key=lambda r: (r["shortfall_pct"] or 0, r["energy_required_mu"] or 0))
                margin = _round(100 * (t["energy_met_mu"] or 0) / (t["energy_required_mu"] or 1), 3)
                tightest.append({"date": t["data_date"], "state_code": code, "state_name": name,
                                 "shortfall_pct": _round(t["shortfall_pct"], 4), "supply_pct_of_required": margin,
                                 "energy_required_mu": _round(t["energy_required_mu"], 2),
                                 "energy_met_mu": _round(t["energy_met_mu"], 2),
                                 "note": "Tightest supply margin of the week (highest reported shortfall %)."})
        unusual.sort(key=lambda r: (r["date"], r["state_code"]))
        tightest.sort(key=lambda r: -(r["shortfall_pct"] or 0))

        # Weekday vs weekend averages
        wk = []
        for code, name in states:
            wd, we = [], []
            for r in rows:
                if r["state_code"] != code or r["energy_required_mu"] is None:
                    continue
                (we if date.fromisoformat(r["data_date"]).weekday() >= 5 else wd).append(r["energy_required_mu"])
            wk.append({"state_code": code, "state_name": name,
                       "weekday_avg_mu": _round(statistics.mean(wd), 2) if wd else None,
                       "weekend_avg_mu": _round(statistics.mean(we), 2) if we else None,
                       "weekend_days": len(we)})

        variability = []
        for code, name in states:
            vals = [r["energy_required_mu"] for r in rows
                    if r["state_code"] == code and r["energy_required_mu"] is not None]
            if len(vals) > 1:
                variability.append({"state_code": code, "state_name": name,
                                    "range_pct": _round(100 * (max(vals) - min(vals)) / statistics.mean(vals), 2)})

        quality_mix = _rows(con, "SELECT COALESCE(source_type,'-') source_type, quality_flag, COUNT(*) rows "
                                 "FROM gold_state_daily GROUP BY 1,2 ORDER BY 3 DESC")
        profile = [{k: r[k] for k in ("state_code", "state_name", "avg_required_mu", "total_required_mu",
                                      "total_energy_met_mu", "total_shortfall_mu", "peak_demand_mw",
                                      "avg_load_factor", "days_with_data", "share_pct")} for r in ranking]
        return {
            "derived_rule": DERIVED_RULE, "dates": dates,
            "state_ranking": ranking, "top_shortfall_state": ranking[0] if ranking else None,
            "daily_comparison": {"dates": dates, "series": series},
            "unusual_days": unusual, "tightest_per_state": tightest,
            "profile": profile, "weekday_weekend": wk, "variability": variability,
            "quality_mix": quality_mix,
            "weekend_note": "Saturday and Sunday in 17-23 Nov 2025 are 22 and 23 Nov.",
        }
    finally:
        con.close()


def lineage(state: str, day: str):
    code = state.upper()
    con = P.connect()
    try:
        gold = con.execute("SELECT * FROM gold_state_daily WHERE state_code=? AND data_date=?", (code, day)).fetchone()
        cands = [dict(r) for r in con.execute(
            "SELECT s.*, b.file_name FROM silver_state_energy s JOIN bronze_file b USING(file_id) "
            "WHERE s.state_code=? AND s.data_date=? ORDER BY s.publish_ts, s.report_type", (code, day))]

        def rank(c):
            try:
                ts = -datetime.fromisoformat(c["publish_ts"]).timestamp()
            except (TypeError, ValueError):
                ts = 0
            return (C.SOURCE_PRIORITY.get(c["report_type"], 9), ts, c["file_id"])

        cands.sort(key=rank)
        out_cands = []
        for i, c in enumerate(cands):
            selected = bool(gold and c["file_id"] == gold["source_file_id"] and c["is_valid"])
            out_cands.append({
                "rank": i + 1, "file_name": c["file_name"], "report_type": c["report_type"],
                "publish_ts": c["publish_ts"], "precision_dp": c["precision_dp"],
                "energy_met_mu": _round(c["energy_met_mu"]), "energy_shortage_mu": _round(c["energy_shortage_mu"]),
                "energy_required_mu": (_round(c["energy_met_mu"] + c["energy_shortage_mu"])
                                       if c["energy_met_mu"] is not None and c["energy_shortage_mu"] is not None else None),
                "max_demand_met_mw": _round(c["max_demand_met_mw"]),
                "is_valid": bool(c["is_valid"]), "flags": _summ(c["dq_flags"]) or [],
                "selected": selected, "status": "selected" if selected else ("invalid" if not c["is_valid"] else "superseded"),
            })
        quarantined = _rows(con, "SELECT file_name, report_type, publish_ts, error, status FROM bronze_file "
                                 "WHERE data_date=? AND status='FAILED' ORDER BY file_name", (day,))
        history = [_change(r) for r in con.execute(
            "SELECT * FROM gold_change_log WHERE state_code=? AND data_date=? ORDER BY change_id", (code, day))]
        return {
            "state": code, "state_name": (gold["state_name"] if gold else C.STATES.get(code, code)), "date": day,
            "gold": _gold_row(gold) if gold else None, "rule": PRIORITY_RULE,
            "candidates": out_cands, "quarantined": quarantined, "history": history,
        }
    finally:
        con.close()


def quality():
    con = P.connect()
    try:
        rows = _rows(con, "SELECT * FROM dq_result")
        order = {"ERROR": 0, "WARN": 1, "INFO": 2}
        rows.sort(key=lambda r: (order.get(r["severity"], 9), r["state_code"] or "", r["data_date"] or ""))
        return rows[:300]
    finally:
        con.close()


def changes(limit: int = 200):
    con = P.connect()
    try:
        rows = [_change(r) for r in con.execute("SELECT * FROM gold_change_log ORDER BY change_id DESC LIMIT ?",
                                                (min(max(limit, 1), 2000),))]
        counts = {r["change_type"]: r["n"] for r in con.execute(
            "SELECT change_type, COUNT(*) n FROM gold_change_log GROUP BY change_type ORDER BY n DESC")}
        return {"changes": rows, "counts": counts}
    finally:
        con.close()


def runs():
    con = P.connect()
    try:
        rows = _rows(con, "SELECT * FROM pipeline_run ORDER BY started_at DESC, run_id DESC")
        return {"runs": rows, "fingerprint": P.gold_fingerprint(con)}
    finally:
        con.close()


def sources():
    con = P.connect()
    try:
        files = _rows(con, "SELECT file_id, file_name, report_type, source, publish_ts, data_date, size_bytes, "
                           "status, error, ingested_at, source_url FROM bronze_file ORDER BY data_date, report_type")
        for f in files:
            f["sha256"] = f.pop("file_id")
            f["sha256_short"] = f["sha256"][:16]
        return {**SOURCES, "files": files,
                "file_counts": _rows(con, "SELECT report_type, status, COUNT(*) n FROM bronze_file GROUP BY 1,2 ORDER BY 1,2")}
    finally:
        con.close()


def ask(question: str):
    return A.respond(question)
