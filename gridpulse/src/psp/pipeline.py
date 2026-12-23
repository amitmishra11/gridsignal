"""Bronze -> silver -> gold pipeline on SQLite.

Design rules
* bronze_file    : immutable raw files, identified by sha256 (re-ingesting is a no-op)
* bronze_record  : verbatim parsed rows (all states, text values) of each file
* silver_state_energy : typed, scoped (3 states x window), one row per file/state/date with DQ flags
* gold_state_daily    : exactly one row per state/date in the window, rebuilt deterministically from silver
* gold_change_log     : every change of a gold row (late file, correction) is recorded
"""
import csv
import hashlib
import json
import shutil
import sqlite3
import statistics
import traceback
import uuid
from datetime import datetime, timedelta, date
from pathlib import Path

from . import config as C
from .parsers import parse_file, ParseError

SCHEMA = """
CREATE TABLE IF NOT EXISTS pipeline_run(run_id TEXT PRIMARY KEY, started_at TEXT, finished_at TEXT, inbox TEXT,
  files_seen INT, files_new INT, files_skipped INT, files_failed INT, gold_inserted INT, gold_updated INT);
CREATE TABLE IF NOT EXISTS bronze_file(file_id TEXT PRIMARY KEY, file_name TEXT, report_type TEXT, source TEXT,
  publish_ts TEXT, source_url TEXT, size_bytes INT, stored_path TEXT, ingested_at TEXT, run_id TEXT,
  status TEXT, error TEXT, data_date TEXT, date_evidence TEXT);
CREATE TABLE IF NOT EXISTS bronze_record(file_id TEXT, row_no INT, region TEXT, state_raw TEXT, values_json TEXT,
  PRIMARY KEY(file_id,row_no));
CREATE TABLE IF NOT EXISTS silver_state_energy(file_id TEXT, state_code TEXT, data_date TEXT, report_type TEXT,
  publish_ts TEXT, max_demand_met_mw REAL, shortage_at_max_demand_mw REAL, energy_met_mu REAL,
  drawal_schedule_mu REAL, od_ud_mu REAL, max_od_mw REAL, energy_shortage_mu REAL,
  precision_dp INT, is_valid INT, dq_flags TEXT, PRIMARY KEY(file_id,state_code));
CREATE TABLE IF NOT EXISTS gold_state_daily(state_code TEXT, state_name TEXT, data_date TEXT,
  energy_met_mu REAL, energy_shortage_mu REAL, energy_required_mu REAL, shortfall_pct REAL,
  max_demand_met_mw REAL, shortage_at_max_demand_mw REAL, load_factor REAL,
  source_file_id TEXT, source_type TEXT, source_published_at TEXT, n_candidates INT, version_no INT,
  quality_flag TEXT, quality_notes TEXT, updated_run_id TEXT, PRIMARY KEY(state_code,data_date));
CREATE TABLE IF NOT EXISTS gold_change_log(change_id INTEGER PRIMARY KEY AUTOINCREMENT, run_id TEXT, state_code TEXT,
  data_date TEXT, change_type TEXT, old_value TEXT, new_value TEXT, reason TEXT, changed_at TEXT);
CREATE TABLE IF NOT EXISTS dq_result(run_id TEXT, check_name TEXT, severity TEXT, state_code TEXT, data_date TEXT, detail TEXT);
CREATE VIEW IF NOT EXISTS daily_state_power AS
  SELECT state_code AS state, data_date AS date, energy_required_mu, energy_met_mu AS energy_supplied_mu,
         energy_shortage_mu AS shortfall_mu, shortfall_pct, source_type AS source_id, source_file_id,
         version_no AS source_version, quality_flag AS quality_status, source_published_at, updated_run_id
  FROM gold_state_daily;
"""


def connect(db_path: Path = C.DB_PATH) -> sqlite3.Connection:
    db_path.parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(db_path)
    con.row_factory = sqlite3.Row
    con.executescript(SCHEMA)
    return con


def now() -> str:
    return datetime.now().replace(microsecond=0).isoformat()


def sha256(p: Path) -> str:
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _num(s: str):
    return None if s.strip() in ("-", "") else float(s)


def read_manifest(inbox: Path) -> dict:
    mf = inbox / "manifest.csv"
    out = {}
    if mf.exists():
        with open(mf, newline="", encoding="utf-8-sig") as f:
            for r in csv.DictReader(f):
                out[r["file_name"]] = r
    return out


def _guess_type(name: str) -> str:
    return "GRIDINDIA_PSP_XLS" if name.lower().endswith((".xls", ".xlsx")) else "GRIDINDIA_PSP_PDF"


# ---------------------------------------------------------------- ingest
def ingest(inbox: Path, con: sqlite3.Connection, run_id: str, stats: dict):
    """Bronze + silver for every file in the inbox. Each file is its own transaction."""
    manifest = read_manifest(inbox)
    files = sorted(p for p in (inbox / "raw" if (inbox / "raw").exists() else inbox).iterdir()
                   if p.suffix.lower() in (".xls", ".xlsx", ".pdf"))
    C.BRONZE_DIR.mkdir(parents=True, exist_ok=True)
    for p in files:
        stats["files_seen"] += 1
        fid = sha256(p)
        prev = con.execute("SELECT status FROM bronze_file WHERE file_id=?", (fid,)).fetchone()
        if prev and prev["status"] == "PARSED":
            stats["files_skipped"] += 1  # idempotent rerun
            continue
        m = manifest.get(p.name, {})
        rtype = m.get("report_type") or _guess_type(p.name)
        publish_ts = m.get("publish_ts_ist") or datetime.fromtimestamp(p.stat().st_mtime).replace(microsecond=0).isoformat()
        stored = C.BRONZE_DIR / f"{fid[:16]}_{p.name}"
        if not stored.exists():
            shutil.copy2(p, stored)
        try:
            rep = parse_file(p, rtype)
            with con:  # one transaction per file: all-or-nothing
                con.execute("DELETE FROM bronze_record WHERE file_id=?", (fid,))
                con.execute("DELETE FROM silver_state_energy WHERE file_id=?", (fid,))
                con.execute("INSERT OR REPLACE INTO bronze_file VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                            (fid, p.name, rtype, m.get("source", "GRID_INDIA"), publish_ts, m.get("source_url"),
                             p.stat().st_size, str(stored), now(), run_id, "PARSED", None,
                             rep.data_date.isoformat(), rep.date_evidence))
                for i, r in enumerate(rep.rows):
                    con.execute("INSERT INTO bronze_record VALUES(?,?,?,?,?)",
                                (fid, i, r["region"], r["state"], json.dumps(r["values"])))
                _to_silver(con, fid, rtype, publish_ts, rep)
            stats["files_new"] += 1
        except (ParseError, Exception) as e:  # quarantine, keep going
            with con:
                con.execute("INSERT OR REPLACE INTO bronze_file VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                            (fid, p.name, rtype, m.get("source", "GRID_INDIA"), publish_ts, m.get("source_url"),
                             p.stat().st_size, str(stored), now(), run_id, "FAILED", f"{type(e).__name__}: {e}", None, None))
            stats["files_failed"] += 1


def _to_silver(con, fid, rtype, publish_ts, rep):
    in_window = C.WINDOW_START <= rep.data_date <= C.WINDOW_END
    for r in rep.rows:
        code = C.STATE_ALIASES.get(r["state"].strip().lower())
        if code is None or not in_window:
            continue  # bronze keeps it, silver is scoped
        v = {k: _num(x) for k, x in zip(C.VALUE_COLUMNS, r["values"])}
        flags = []
        if "MISMATCH" in rep.date_evidence:
            flags.append("DATE_MISMATCH")
        if any(v[k] is None for k in ("energy_met_mu", "energy_shortage_mu")):
            flags.append("MISSING_VALUE")
        if any(x is not None and x < 0 for x in (v["energy_met_mu"], v["energy_shortage_mu"], v["max_demand_met_mw"])):
            flags.append("NEGATIVE_VALUE")
        if v["energy_met_mu"] == 0:
            flags.append("ZERO_ENERGY_MET")
        if v["energy_met_mu"] and v["max_demand_met_mw"]:
            lf = v["energy_met_mu"] / (v["max_demand_met_mw"] * 24 / 1000)
            if not C.LOAD_FACTOR_RANGE[0] <= lf <= C.LOAD_FACTOR_RANGE[1]:
                flags.append("LOAD_FACTOR_IMPLAUSIBLE")
        blocking = {"DATE_MISMATCH", "MISSING_VALUE", "NEGATIVE_VALUE", "ZERO_ENERGY_MET"}
        valid = 0 if blocking & set(flags) else 1
        con.execute("INSERT OR REPLACE INTO silver_state_energy VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                    (fid, code, rep.data_date.isoformat(), rtype, publish_ts, v["max_demand_met_mw"],
                     v["shortage_at_max_demand_mw"], v["energy_met_mu"], v["drawal_schedule_mu"], v["od_ud_mu"],
                     v["max_od_mw"], v["energy_shortage_mu"], C.SOURCE_PRECISION_DP[rtype], valid, json.dumps(flags)))


# ---------------------------------------------------------------- gold
def _daterange():
    d = C.WINDOW_START
    while d <= C.WINDOW_END:
        yield d
        d += timedelta(days=1)


def build_gold(con, run_id: str, stats: dict):
    """Pick one record per state/day by rule, derive measures, log every change."""
    for code, name in C.STATES.items():
        for d in _daterange():
            ds = d.isoformat()
            cands = [dict(r) for r in con.execute(
                "SELECT * FROM silver_state_energy WHERE state_code=? AND data_date=? AND is_valid=1", (code, ds))]
            cands.sort(key=lambda r: (C.SOURCE_PRIORITY[r["report_type"]], _neg_ts(r["publish_ts"]), r["file_id"]))
            new = _gold_row(code, name, ds, cands)
            old = con.execute("SELECT * FROM gold_state_daily WHERE state_code=? AND data_date=?", (code, ds)).fetchone()
            if old is None:
                new["version_no"] = 1
                _upsert(con, new, run_id)
                con.execute("INSERT INTO gold_change_log(run_id,state_code,data_date,change_type,old_value,new_value,reason,changed_at)"
                            " VALUES(?,?,?,?,?,?,?,?)", (run_id, code, ds, "INSERT", None, _summ(new), new["quality_flag"], now()))
                stats["gold_inserted"] += 1
            else:
                keys = ("energy_met_mu", "energy_shortage_mu", "source_file_id", "max_demand_met_mw", "quality_flag", "n_candidates")
                if any(old[k] != new[k] for k in keys):
                    new["version_no"] = old["version_no"] + 1
                    ctype = _change_type(old, new)
                    _upsert(con, new, run_id)
                    con.execute("INSERT INTO gold_change_log(run_id,state_code,data_date,change_type,old_value,new_value,reason,changed_at)"
                                " VALUES(?,?,?,?,?,?,?,?)", (run_id, code, ds, ctype, _summ(dict(old)), _summ(new),
                                                             f"{old['source_type']}->{new['source_type']}; flag {old['quality_flag']}->{new['quality_flag']}", now()))
                    stats["gold_updated"] += 1
    con.commit()


def _change_type(old, new):
    if old["energy_met_mu"] is None:
        return "LATE_ARRIVAL"
    if old["source_type"] != new["source_type"]:
        return "SOURCE_UPGRADE"
    if (old["energy_met_mu"], old["energy_shortage_mu"]) != (new["energy_met_mu"], new["energy_shortage_mu"]):
        return "CORRECTION"
    return "REFRESH"


def _neg_ts(ts):  # sort descending on publish timestamp via a string complement
    return "".join(chr(0x10FFFF - ord(c)) for c in ts or "")


def _summ(r):
    return json.dumps({k: r.get(k) for k in ("energy_met_mu", "energy_shortage_mu", "energy_required_mu", "source_type", "source_file_id")}, sort_keys=True)


def _gold_row(code, name, ds, cands):
    base = dict(state_code=code, state_name=name, data_date=ds, n_candidates=len(cands), updated_run_id=None)
    if not cands:
        return {**base, **dict(energy_met_mu=None, energy_shortage_mu=None, energy_required_mu=None, shortfall_pct=None,
                               max_demand_met_mw=None, shortage_at_max_demand_mw=None, load_factor=None, source_file_id=None,
                               source_type=None, source_published_at=None, quality_flag="MISSING",
                               quality_notes="No valid report for this state/day (late, absent or quarantined).")}
    best = cands[0]
    met, short = best["energy_met_mu"], best["energy_shortage_mu"]
    req = round(met + short, 3)
    notes, flags = [], []
    if best["report_type"].endswith("PDF"):
        flags.append("FALLBACK_PDF"); notes.append("Only the PDF was available: values rounded to 0.1 MU.")
    pub = datetime.fromisoformat(min(c["publish_ts"] for c in cands))  # first publication of this day
    if pub.date() > date.fromisoformat(ds) + timedelta(days=C.LATE_AFTER_DAYS):
        flags.append("LATE_ARRIVAL"); notes.append(f"Published {pub.date()}, {(pub.date() - date.fromisoformat(ds)).days} days after the data date.")
    same = [c for c in cands if c["report_type"] == best["report_type"]]
    if len(same) > 1 and any(abs(c["energy_met_mu"] - met) > 1e-9 or abs(c["energy_shortage_mu"] - short) > 1e-9 for c in same[1:]):
        flags.append("REVISED"); notes.append(f"{len(same)} versions of the same report differ; latest publication used.")
    other = [c for c in cands if c["report_type"] != best["report_type"]]
    if other and best["report_type"].endswith("XLS"):
        diff = max(abs(c["energy_met_mu"] - met) for c in other)
        if diff > C.XLS_PDF_TOLERANCE_MU:
            flags.append("SOURCE_DISAGREE"); notes.append(f"XLS and PDF energy_met differ by {diff:.2f} MU (> rounding tolerance).")
    if best["dq_flags"] != "[]":
        flags.append("WARN_" + "_".join(json.loads(best["dq_flags"])))
    lf = round(met / (best["max_demand_met_mw"] * 24 / 1000), 3) if best["max_demand_met_mw"] else None
    return {**base, **dict(energy_met_mu=met, energy_shortage_mu=short, energy_required_mu=req,
                           shortfall_pct=round(100 * short / req, 3) if req else None,
                           max_demand_met_mw=best["max_demand_met_mw"], shortage_at_max_demand_mw=best["shortage_at_max_demand_mw"],
                           load_factor=lf, source_file_id=best["file_id"], source_type=best["report_type"],
                           source_published_at=best["publish_ts"], quality_flag="|".join(flags) or "OK", quality_notes=" ".join(notes))}


def _upsert(con, r, run_id):
    r = {**r, "updated_run_id": run_id}
    cols = ["state_code", "state_name", "data_date", "energy_met_mu", "energy_shortage_mu", "energy_required_mu", "shortfall_pct",
            "max_demand_met_mw", "shortage_at_max_demand_mw", "load_factor", "source_file_id", "source_type",
            "source_published_at", "n_candidates", "version_no", "quality_flag", "quality_notes", "updated_run_id"]
    con.execute(f"INSERT OR REPLACE INTO gold_state_daily({','.join(cols)}) VALUES({','.join('?' * len(cols))})", [r[c] for c in cols])


# ---------------------------------------------------------------- data quality report
def run_dq(con, run_id: str):
    """Window-level checks that need several rows; row-level checks live in silver flags."""
    ins = lambda *a: con.execute("INSERT INTO dq_result VALUES(?,?,?,?,?,?)", (run_id, *a))
    for code in C.STATES:
        rows = {r["data_date"]: r for r in con.execute("SELECT * FROM gold_state_daily WHERE state_code=?", (code,))}
        vals = [r["energy_met_mu"] for r in rows.values() if r["energy_met_mu"] is not None]
        med = statistics.median(vals) if vals else None
        for ds in sorted(rows):
            r = rows[ds]
            if r["quality_flag"] == "MISSING":
                ins("COMPLETENESS", "ERROR", code, ds, "no valid record")
            elif med and not C.OUTLIER_RATIO[0] <= r["energy_met_mu"] / med <= C.OUTLIER_RATIO[1]:
                ins("OUTLIER_VS_MEDIAN", "WARN", code, ds, f"{r['energy_met_mu']} vs median {med}")
            if r["quality_flag"] not in ("OK", "MISSING"):
                ins("FLAGGED", "INFO", code, ds, r["quality_flag"])
    for f in con.execute("SELECT file_name,error FROM bronze_file WHERE status='FAILED'"):
        ins("FILE_QUARANTINED", "ERROR", None, None, f"{f['file_name']}: {f['error']}")
    n = con.execute("SELECT COUNT(*) FROM silver_state_energy WHERE is_valid=0").fetchone()[0]
    if n:
        ins("SILVER_INVALID_ROWS", "WARN", None, None, f"{n} silver rows excluded from gold")
    con.commit()


def gold_fingerprint(con) -> str:
    """Hash of business content (no run ids / timestamps) to prove reruns are idempotent."""
    rows = con.execute("SELECT state_code,data_date,energy_met_mu,energy_shortage_mu,energy_required_mu,source_file_id,quality_flag "
                       "FROM gold_state_daily ORDER BY 1,2").fetchall()
    return hashlib.sha256(json.dumps([tuple(r) for r in rows]).encode()).hexdigest()[:16]


def run(inbox: Path, db_path: Path = C.DB_PATH) -> dict:
    con = connect(db_path)
    run_id = uuid.uuid4().hex[:8]
    stats = dict(files_seen=0, files_new=0, files_skipped=0, files_failed=0, gold_inserted=0, gold_updated=0)
    t0 = now()
    ingest(Path(inbox), con, run_id, stats)
    build_gold(con, run_id, stats)  # always rebuilt from silver: safe to rerun, order of arrival irrelevant
    run_dq(con, run_id)
    con.execute("INSERT INTO pipeline_run VALUES(?,?,?,?,?,?,?,?,?,?)",
                (run_id, t0, now(), str(inbox), *[stats[k] for k in ("files_seen", "files_new", "files_skipped", "files_failed", "gold_inserted", "gold_updated")]))
    con.commit()
    stats.update(run_id=run_id, fingerprint=gold_fingerprint(con),
                 gold_rows=con.execute("SELECT COUNT(*) FROM gold_state_daily").fetchone()[0])
    con.close()
    return stats
