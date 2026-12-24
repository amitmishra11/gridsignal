"""Bronze -> silver -> gold weather pipeline (SQLite)."""
import gzip
import hashlib
import json
import shutil
import sqlite3
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path

import numpy as np

from . import config as C, geo

SCHEMA = """
CREATE TABLE IF NOT EXISTS bronze_file(
  file_id TEXT PRIMARY KEY, file_name TEXT, product TEXT, issue_ts TEXT, known_ts TEXT, fetch_ts TEXT,
  source TEXT, size_bytes INT, status TEXT, error TEXT, run_id TEXT, loaded_at TEXT);
CREATE TABLE IF NOT EXISTS silver_grid(
  file_id TEXT, product TEXT, issue_ts TEXT, known_ts TEXT, valid_ts TEXT, lat REAL, lon REAL,
  variable TEXT, value REAL, PRIMARY KEY(file_id, valid_ts, lat, lon, variable));
CREATE TABLE IF NOT EXISTS silver_region_hourly(
  file_id TEXT, product TEXT, issue_ts TEXT, known_ts TEXT, region_id TEXT, valid_ts TEXT,
  variable TEXT, value REAL, PRIMARY KEY(file_id, region_id, valid_ts, variable));
CREATE INDEX IF NOT EXISTS ix_srh ON silver_region_hourly(product, region_id, variable, valid_ts);
CREATE TABLE IF NOT EXISTS dq_result(run_id TEXT, file_id TEXT, check_name TEXT, status TEXT, detail TEXT);
CREATE TABLE IF NOT EXISTS gold_actual_daily(
  region_id TEXT, date TEXT, metric TEXT, value REAL, n_hours INT, product TEXT, known_ts TEXT,
  flag TEXT, version_no INT, PRIMARY KEY(region_id, date, metric));
CREATE TABLE IF NOT EXISTS gold_forecast_daily(
  region_id TEXT, issue_ts TEXT, date TEXT, metric TEXT, lead_days INT, value REAL, n_hours INT,
  known_ts TEXT, flag TEXT, PRIMARY KEY(region_id, issue_ts, date, metric));
CREATE TABLE IF NOT EXISTS gold_change_log(
  change_id INTEGER PRIMARY KEY AUTOINCREMENT, run_id TEXT, tbl TEXT, key TEXT, change_type TEXT,
  old_value REAL, new_value REAL, reason TEXT);
CREATE TABLE IF NOT EXISTS pipeline_run(run_id TEXT PRIMARY KEY, started_at TEXT, summary TEXT);
"""


def connect(db=None):
    db = Path(db or C.DB_PATH)
    db.parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(db)
    con.row_factory = sqlite3.Row
    con.executescript(SCHEMA)
    return con


class ParseError(Exception):
    pass


def read_manifest(inbox):
    out = {}
    p = Path(inbox) / "manifest.jsonl"
    for line in p.read_text(encoding="utf-8-sig").splitlines():
        if line.strip():
            m = json.loads(line)
            out[m["file_name"]] = m
    return out


def parse_payload(path, meta):
    """-> list of (valid_ts, lat, lon, variable, value|None). Raises ParseError on structural problems."""
    try:
        with gzip.open(path, "rt", encoding="utf-8") as f:
            doc = json.load(f)
    except Exception as e:
        raise ParseError(f"cannot read payload: {e}")
    resp = doc.get("responses")
    nodes = geo.nodes()
    if not isinstance(resp, list) or len(resp) != len(nodes):
        raise ParseError(f"expected {len(nodes)} locations, got {len(resp) if isinstance(resp, list) else 'none'}")
    rows = []
    for (rlat, rlon), r in zip(nodes, resp):
        if abs(r.get("latitude", 1e9) - rlat) > C.GRID_TOL_DEG or abs(r.get("longitude", 1e9) - rlon) > C.GRID_TOL_DEG:
            raise ParseError(f"grid node mismatch: asked ({rlat},{rlon}) got ({r.get('latitude')},{r.get('longitude')})")
        units, h = r.get("hourly_units", {}), r.get("hourly", {})
        times = h.get("time")
        if not times:
            raise ParseError("no hourly time axis")
        for v, (unit, lo, hi) in C.VARIABLES.items():
            if units.get(v) != unit:
                raise ParseError(f"unit change for {v}: {units.get(v)!r} != {unit!r}")
            vals = h.get(v)
            if vals is None or len(vals) != len(times):
                raise ParseError(f"variable {v} missing or length mismatch")
            for t, x in zip(times, vals):
                rows.append((t, rlat, rlon, v, x))
    return rows


def to_region_hourly(rows):
    """Area-weighted regional hourly means; needs >= 90% of the region's weight to be valid."""
    nodes = geo.nodes()
    nidx = {n: i for i, n in enumerate(nodes)}
    times = sorted({r[0] for r in rows})
    tidx = {t: i for i, t in enumerate(times)}
    arr = {v: np.full((len(nodes), len(times)), np.nan) for v in C.VARIABLES}
    for t, la, lo, v, x in rows:
        if x is not None:
            arr[v][nidx[(la, lo)], tidx[t]] = x
    W = geo.weights()
    out = []
    for rid, wd in W.items():
        w = np.zeros(len(nodes))
        for n, val in wd.items():
            w[nidx[n]] = val
        for v, a in arr.items():
            m = ~np.isnan(a)
            cov = w @ m
            num = w @ np.where(m, a, 0.0)
            with np.errstate(invalid="ignore", divide="ignore"):
                val = num / cov
            for j, t in enumerate(times):
                if cov[j] >= 0.9:
                    out.append((rid, t, v, float(val[j])))
    return out


def sha256(p):
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def load_file(con, path, meta, run_id):
    fid = sha256(path)
    row = con.execute("SELECT status FROM bronze_file WHERE file_id=?", (fid,)).fetchone()
    if row and row["status"] == "LOADED":
        return "skipped"
    now = datetime.now(timezone.utc).isoformat(timespec="seconds")
    C.BRONZE_DIR.mkdir(parents=True, exist_ok=True)
    keep = C.BRONZE_DIR / f"{fid}.json.gz"
    if not keep.exists():
        shutil.copy2(path, keep)
    base = (fid, meta["file_name"], meta["product"], meta.get("issue_ts"),
            meta.get("known_ts") or meta["fetch_ts"], meta["fetch_ts"], meta.get("source"), Path(path).stat().st_size)
    try:
        if meta["product"] not in C.PRODUCTS:
            raise ParseError(f"unknown product {meta['product']}")
        rows = parse_payload(path, meta)
        nulls = sum(1 for r in rows if r[4] is None)
        oor = 0
        clean = []
        for t, la, lo, v, x in rows:
            if x is not None and not (C.VARIABLES[v][1] <= x <= C.VARIABLES[v][2]):
                oor += 1
                x = None
            clean.append((t, la, lo, v, x))
        reg = to_region_hourly(clean)
        known, issue, prod = base[4], meta.get("issue_ts"), meta["product"]
        with con:
            con.execute("DELETE FROM silver_grid WHERE file_id=?", (fid,))
            con.execute("DELETE FROM silver_region_hourly WHERE file_id=?", (fid,))
            con.executemany("INSERT INTO silver_grid VALUES(?,?,?,?,?,?,?,?,?)",
                            [(fid, prod, issue, known, t, la, lo, v, x) for t, la, lo, v, x in clean if x is not None])
            con.executemany("INSERT INTO silver_region_hourly VALUES(?,?,?,?,?,?,?,?)",
                            [(fid, prod, issue, known, rid, t, v, x) for rid, t, v, x in reg])
            con.execute("INSERT OR REPLACE INTO bronze_file VALUES(?,?,?,?,?,?,?,?,'LOADED',NULL,?,?)", base + (run_id, now))
            dq = [("grid_node_match", "PASS", "all nodes within tolerance"), ("units", "PASS", "match expected"),
                  ("null_values", "WARN" if nulls else "PASS", f"{nulls} null values"),
                  ("range", "WARN" if oor else "PASS", f"{oor} out-of-range values dropped")]
            con.executemany("INSERT INTO dq_result VALUES(?,?,?,?,?)", [(run_id, fid, a, b, c) for a, b, c in dq])
        return "loaded"
    except ParseError as e:
        with con:
            con.execute("INSERT OR REPLACE INTO bronze_file VALUES(?,?,?,?,?,?,?,?,'FAILED',?,?,?)",
                        base + (str(e), run_id, now))
            con.execute("INSERT INTO dq_result VALUES(?,?,?,?,?)", (run_id, fid, "parse", "FAIL", str(e)))
        return "failed"


# ---------------------------------------------------------------- gold

def _ist(valid_ts):
    return datetime.fromisoformat(valid_ts) + timedelta(minutes=C.IST_OFFSET_MIN)


def _agg(vals, how):
    a = np.array(vals)
    return float({"mean": a.mean, "min": a.min, "max": a.max, "sum": a.sum}[how]())


def best_hourly(con, kind, as_of=None):
    """Hourly region series after applying the version rules.

    actual   : per (region, hour, variable) highest product tier wins, then latest known_ts.
    forecast : per (run, region, hour, variable) latest known_ts wins.
    as_of    : ignore anything with known_ts > as_of (what could we have known then?)."""
    prods = [p for p, d in C.PRODUCTS.items() if d["kind"] == kind]
    q = ("SELECT product, issue_ts, known_ts, region_id, valid_ts, variable, value FROM silver_region_hourly "
         f"WHERE product IN ({','.join('?' * len(prods))})")
    args = list(prods)
    if as_of:
        q += " AND known_ts<=?"
        args.append(as_of)
    best = {}
    for r in con.execute(q, args):
        key = (r["issue_ts"], r["region_id"], r["valid_ts"], r["variable"]) if kind == "forecast" else \
              (r["region_id"], r["valid_ts"], r["variable"])
        rank = (C.PRODUCTS[r["product"]]["tier"], r["known_ts"])
        if key not in best or rank > best[key][0]:
            best[key] = (rank, r["product"], r["known_ts"], r["value"])
    return best


def build_actual(con, as_of=None):
    """-> {(region, date, metric): (value, n_hours, product, known_ts, flag)}"""
    days = {}
    for (rid, t, v), (rank, prod, known, val) in best_hourly(con, "actual", as_of).items():
        days.setdefault((rid, _ist(t).date().isoformat(), v), []).append((val, prod, known))
    out = {}
    for (rid, d, v), items in days.items():
        for how in C.DAILY_AGG[v]:
            flags = []
            prods = {p for _, p, _ in items}
            if "ERA5_PRELIM" in prods:
                flags.append("PRELIMINARY")
            if len(items) < C.MIN_HOURS_FULL_DAY:
                flags.append("PARTIAL_DAY")
            prod = "ERA5_PRELIM" if "ERA5_PRELIM" in prods else "ERA5_FINAL"
            out[(rid, d, f"{v}_{how}")] = (_agg([i[0] for i in items], how), len(items), prod,
                                           max(i[2] for i in items), "|".join(flags) or "OK")
    return out


def build_forecast(con, as_of=None):
    days = {}
    for (issue, rid, t, v), (rank, prod, known, val) in best_hourly(con, "forecast", as_of).items():
        days.setdefault((rid, issue, _ist(t).date().isoformat(), v), []).append((val, known))
    out = {}
    for (rid, issue, d, v), items in days.items():
        lead = (datetime.fromisoformat(d).date() - _ist(issue).date()).days
        known = max(i[1] for i in items)
        flags = []
        if len(items) < C.MIN_HOURS_FULL_DAY:
            flags.append("PARTIAL_DAY")
        if datetime.fromisoformat(known) - datetime.fromisoformat(issue) > timedelta(hours=24):
            flags.append("LATE_ARRIVAL")
        for how in C.DAILY_AGG[v]:
            out[(rid, issue, d, f"{v}_{how}")] = (_agg([i[0] for i in items], how), lead, len(items), known,
                                                  "|".join(flags) or "OK")
    return out


def _upsert_actual(con, new, run_id):
    old = {(r["region_id"], r["date"], r["metric"]): r for r in con.execute("SELECT * FROM gold_actual_daily")}
    ins = upd = 0
    for k, (val, n, prod, known, flag) in new.items():
        o = old.get(k)
        if o is None:
            con.execute("INSERT INTO gold_actual_daily VALUES(?,?,?,?,?,?,?,?,1)", (*k, val, n, prod, known, flag))
            con.execute("INSERT INTO gold_change_log(run_id,tbl,key,change_type,old_value,new_value,reason) VALUES(?,?,?,?,?,?,?)",
                        (run_id, "actual", "|".join(k), "INSERT", None, val, f"{prod} flag {flag}"))
            ins += 1
        elif (abs(o["value"] - val) > 1e-9 or o["product"] != prod or o["n_hours"] != n
              or "|".join([x for x in o["flag"].split("|") if x != "REVISED"] or ["OK"]) != flag):
            revised = "REVISED" in o["flag"] or o["product"] != prod
            flag2 = "|".join([x for x in flag.split("|") if x != "OK"] + (["REVISED"] if revised else [])) or "OK"
            ctype = ("CORRECTION" if abs(o["value"] - val) > 1e-9 else "PROMOTION") if o["product"] != prod else "REFRESH"
            con.execute("UPDATE gold_actual_daily SET value=?,n_hours=?,product=?,known_ts=?,flag=?,version_no=version_no+1 "
                        "WHERE region_id=? AND date=? AND metric=?", (val, n, prod, known, flag2, *k))
            con.execute("INSERT INTO gold_change_log(run_id,tbl,key,change_type,old_value,new_value,reason) VALUES(?,?,?,?,?,?,?)",
                        (run_id, "actual", "|".join(k), ctype, o["value"], val, f"{o['product']}->{prod}; flag {o['flag']}->{flag2}"))
            upd += 1
    return ins, upd


def _upsert_forecast(con, new, run_id):
    old = {(r["region_id"], r["issue_ts"], r["date"], r["metric"]): r for r in con.execute("SELECT * FROM gold_forecast_daily")}
    ins = upd = 0
    for k, (val, lead, n, known, flag) in new.items():
        o = old.get(k)
        if o is None:
            con.execute("INSERT INTO gold_forecast_daily VALUES(?,?,?,?,?,?,?,?,?)", (*k[:3], k[3], lead, val, n, known, flag))
            ins += 1
            if "LATE_ARRIVAL" in flag:
                con.execute("INSERT INTO gold_change_log(run_id,tbl,key,change_type,old_value,new_value,reason) VALUES(?,?,?,?,?,?,?)",
                            (run_id, "forecast", "|".join(k), "LATE_ARRIVAL", None, val, f"run {k[1]} known {known}"))
        elif abs(o["value"] - val) > 1e-9 or o["flag"] != flag or o["n_hours"] != n:
            con.execute("UPDATE gold_forecast_daily SET value=?,n_hours=?,known_ts=?,flag=? WHERE region_id=? AND issue_ts=? AND date=? AND metric=?",
                        (val, n, known, flag, *k))
            con.execute("INSERT INTO gold_change_log(run_id,tbl,key,change_type,old_value,new_value,reason) VALUES(?,?,?,?,?,?,?)",
                        (run_id, "forecast", "|".join(k), "REFRESH", o["value"], val, "re-delivered run"))
            upd += 1
    return ins, upd


def fingerprint(con):
    h = hashlib.sha256()
    for t, cols in (("gold_actual_daily", "region_id,date,metric,value,product,flag"),
                    ("gold_forecast_daily", "region_id,issue_ts,date,metric,value,flag")):
        for r in con.execute(f"SELECT {cols} FROM {t} ORDER BY 1,2,3,4"):
            h.update("|".join(f"{x:.4f}" if isinstance(x, float) else str(x) for x in r).encode())
    return h.hexdigest()[:16]


def run(inbox=None, db=None):
    inbox = Path(inbox or C.SAMPLES_DIR)
    con = connect(db)
    run_id = uuid.uuid4().hex[:8]
    man = read_manifest(inbox)
    stats = {"files_seen": 0, "files_new": 0, "files_skipped": 0, "files_failed": 0}
    for name in sorted(man, key=lambda n: (man[n].get("known_ts") or man[n]["fetch_ts"], n)):
        p = inbox / "raw" / name
        if not p.exists():
            continue
        stats["files_seen"] += 1
        r = load_file(con, p, man[name], run_id)
        stats[{"loaded": "files_new", "skipped": "files_skipped", "failed": "files_failed"}[r]] += 1
    with con:
        ai, au = _upsert_actual(con, build_actual(con), run_id)
        fi, fu = _upsert_forecast(con, build_forecast(con), run_id)
        stats.update(actual_inserted=ai, actual_updated=au, forecast_inserted=fi, forecast_updated=fu)
        stats["fingerprint"] = fingerprint(con)
        stats["run_id"] = run_id
        con.execute("INSERT INTO pipeline_run VALUES(?,?,?)",
                    (run_id, datetime.now(timezone.utc).isoformat(timespec="seconds"), json.dumps(stats)))
    # Point lookups read silver_grid by (lat, lon, variable, valid_ts): index once, after bulk inserts.
    con.execute("CREATE INDEX IF NOT EXISTS ix_sg_point ON silver_grid(lat, lon, variable, valid_ts)")
    con.commit()
    return stats

