"""Small deterministic Q&A agent over the weather gold layer (no LLM / no API key needed).

It recognises a region or district, a metric, a date or date range and an intent
(daily value, average/total, ranking, forecast, forecast-vs-reanalysis, point query, as-of),
answers from the curated tables, and always reports flags and the standing caveats.
`respond()` returns the tool result; `answer()` returns plain text.
"""
import re
from datetime import date, datetime, timedelta

from . import config as C, geo, pipeline as P, query as Q

STANDING = ("Values are area-weighted means over region polygons on a 0.25 deg (~25 km) grid. ERA5 is a reanalysis, "
            "not station data. Forecast error is measured against ERA5, not ground truth. Daily figures use IST civil "
            "days; hourly values are UTC. Districts smaller than a grid cell share their neighbours' values.")
SIKKIM_NOTE = ("Sikkim is hilly: the 0.25 deg grid is coarse there, so treat these values and forecast errors "
               "with caution.")

WINDOW = (date(2026, 12, 7), date(2026, 12, 13))
MONTHS = {"jan": 1, "january": 1, "feb": 2, "february": 2, "mar": 3, "march": 3, "apr": 4, "april": 4, "may": 5,
          "jun": 6, "june": 6, "jul": 7, "july": 7, "aug": 8, "august": 8, "sep": 9, "sept": 9, "september": 9,
          "oct": 10, "october": 10, "nov": 11, "november": 11, "dec": 12, "december": 12}
MONTH_RE = (r"(jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|jun(?:e)?|jul(?:y)?|aug(?:ust)?|"
            r"sep(?:t|tember)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)")

VAR_LABEL = {"temperature_2m": "2 m temperature", "wind_speed_10m": "10 m wind speed",
             "wind_speed_100m": "100 m wind speed", "precipitation": "precipitation",
             "shortwave_radiation": "solar radiation (GHI)", "cloud_cover": "cloud cover",
             "dew_point_2m": "2 m dewpoint"}
VAR_PLAIN = {"temperature_2m": "temperature", "wind_speed_10m": "wind speed", "wind_speed_100m": "100 m wind speed",
             "precipitation": "precipitation", "shortwave_radiation": "solar radiation", "cloud_cover": "cloud cover",
             "dew_point_2m": "dewpoint"}
AGG_LABEL = {"mean": "daily mean", "min": "daily min", "max": "daily max", "sum": "daily total"}

METRIC_RULES = [
    (r"\b(rain\w*|precip\w*|wet\w*|drizzle|monsoon)\b", "precipitation_sum"),
    (r"\b(dew\s*point|dewpoint|humidity|humid|moist\w*)\b", "dew_point_2m_mean"),
    (r"\b(wind\w*|gust\w*|breeze)\b", "wind_speed_10m_mean"),
    (r"\b(cloud\w*|overcast|sky\s+cover)\b", "cloud_cover_mean"),
    (r"\b(solar|radiation|ghi|sun\w*|insolation)\b", "shortwave_radiation_mean"),
    (r"\b(temp\w*|hot\w*|heat|cold\w*|cool\w*|warm\w*|degree)\b", "temperature_2m_mean"),
]
VAR_RULES = [
    (r"\b(rain\w*|precip\w*|wet\w*)\b", "precipitation"),
    (r"\b(dew\s*point|dewpoint|humidity|humid|moist\w*)\b", "dew_point_2m"),
    (r"\b(wind\w*|gust\w*|breeze)\b", "wind_speed_10m"),
    (r"\b(cloud\w*|overcast)\b", "cloud_cover"),
    (r"\b(solar|radiation|ghi|sun\w*)\b", "shortwave_radiation"),
    (r"\b(temp\w*|hot\w*|heat|cold\w*|cool\w*|warm\w*)\b", "temperature_2m"),
]
ALIASES = {
    "MH": ["maharashtra", "konkan"],
    "GA": ["goa"],
    "TR": ["tripura"],
    "SK": ["sikkim"],
    "MH-MUMBAI": ["mumbai city", "mumbai"],
    "MH-MUMBAI_SUBURBAN": ["mumbai suburban", "suburban mumbai"],
    "GA-NORTH_GOA": ["north goa", "panaji"],
    "GA-SOUTH_GOA": ["south goa", "margao"],
    "SK-EAST_DISTRICT": ["east district", "gangtok"],
    "TR-WEST_TRIPURA": ["west tripura", "agartala"],
}


def metric_info(metric: str) -> dict:
    var, agg = metric.rsplit("_", 1)
    unit = C.VARIABLES.get(var, ("",))[0]
    return {"key": metric, "variable": var, "agg": agg, "unit": unit,
            "label": f"{VAR_PLAIN.get(var, var)} ({AGG_LABEL.get(agg, agg)}, {unit})"}


def _expand(year, month, a, b):
    out = []
    try:
        if b < a:
            a, b = b, a
        d = date(year, month, a)
        while d <= date(year, month, b) and len(out) < 40:
            out.append(d)
            d += timedelta(days=1)
    except ValueError:
        pass
    return out


def parse_dates(ql: str):
    days = set()
    for m in re.finditer(r"\b(2026-\d{2}-\d{2})\b", ql):
        try:
            days.add(date.fromisoformat(m.group(1)))
        except ValueError:
            pass
    # "8-10 Dec", "from 8 to 10 December 2026", "between 8 and 10 dec"
    for m in re.finditer(rf"\b(\d{{1,2}})(?:st|nd|rd|th)?\s*(?:-|\u2013|\u2014|to|through|thru|and|,)\s*"
                         rf"(\d{{1,2}})(?:st|nd|rd|th)?\s*(?:of\s+)?{MONTH_RE}(?:\s+2026)?\b", ql):
        mo = MONTHS[m.group(3)]
        days.update(_expand(2026, mo, int(m.group(1)), int(m.group(2))))
    # "10 Dec", "10th of December 2026"
    for m in re.finditer(rf"\b(\d{{1,2}})(?:st|nd|rd|th)?\s*(?:of\s+)?{MONTH_RE}(?:\s+2026)?\b", ql):
        mo = MONTHS[m.group(2)]
        days.update(_expand(2026, mo, int(m.group(1)), int(m.group(1))))
    # "Dec 10", "December 10-12"
    for m in re.finditer(rf"\b{MONTH_RE}\s+(\d{{1,2}})(?:st|nd|rd|th)?"
                         rf"(?:\s*(?:-|\u2013|\u2014|to|through)\s*(\d{{1,2}})(?:st|nd|rd|th)?)?\b", ql):
        mo = MONTHS[m.group(1)]
        days.update(_expand(2026, mo, int(m.group(2)), int(m.group(3) or m.group(2))))
    return sorted(d for d in days if d.year == 2026)


def parse_as_of(ql: str):
    m = re.search(r"as\s+of\s+(2026-\d{2}-\d{2}(?:[t ]\d{2}:?\d{2}(?::?\d{2})?)?)", ql)
    if m:
        s = m.group(1).upper().replace(" ", "T").replace("Z", "")
        val = datetime.fromisoformat(s if len(s) > 10 else s + "T00:00:00")
        return val.isoformat(timespec="seconds")
    m = re.search(rf"as\s+of\s+(\d{{1,2}})\s+{MONTH_RE}(?:\s+(\d{{1,2}})(?::(\d{{2}}))?)?", ql)
    if m:
        hh = int(m.group(3) or 0)
        mm = int(m.group(4) or 0)
        try:
            return datetime(2026, MONTHS[m.group(2)], int(m.group(1)), hh, mm).isoformat(timespec="seconds")
        except ValueError:
            return None
    return None


def find_regions(ql: str):
    regs = geo.regions()
    text = " " + re.sub(r"[^a-z0-9]+", " ", ql) + " "
    order = sorted(regs.values(), key=lambda r: (0 if r["level"] == "district" else 1, -len(r["name"])))
    found = []
    for r in order:
        keys = sorted(ALIASES.get(r["region_id"], [r["name"].lower()]), key=len, reverse=True)
        for k in keys:
            pat = " " + k.lower() + " "
            if pat in text:
                text = text.replace(pat, " ")
                found.append(r["region_id"])
                break
    districts = [rid for rid in found if regs[rid]["level"] == "district"]
    states = [rid for rid in found if regs[rid]["level"] == "state"]
    if districts:
        return districts
    if states and re.search(r"\bdistricts?\b", ql):
        out = []
        for s in states:
            out += [rid for rid, r in regs.items() if r["level"] == "district" and rid.startswith(s + "-")]
        return out
    return states


def _daily(con, region_ids, metric, d0, d1, as_of=None):
    if as_of:
        acc = P.build_actual(con, as_of)
        out = []
        for (rid, d, m), v in acc.items():
            if m == metric and rid in region_ids and d0 <= d <= d1:
                out.append({"region_id": rid, "date": d, "value": v[0], "n_hours": v[1], "product": v[2],
                            "known_ts": v[3], "flag": v[4], "version_no": None})
        out.sort(key=lambda r: (r["region_id"], r["date"]))
        return out
    q = ("SELECT region_id, date, value, n_hours, product, known_ts, flag, version_no FROM gold_actual_daily "
         f"WHERE metric=? AND date BETWEEN ? AND ? AND region_id IN ({','.join('?' * len(region_ids))}) "
         "ORDER BY region_id, date")
    return [dict(r) for r in con.execute(q, [metric, d0, d1, *region_ids])]


def _flag_summary(rows):
    counts = {}
    for r in rows:
        for f in str(r.get("flag") or "OK").split("|"):
            if f and f != "OK":
                counts[f] = counts.get(f, 0) + 1
    return [{"flag": k, "rows": v} for k, v in sorted(counts.items(), key=lambda x: (-x[1], x[0]))]


def _agg_value(vals, how):
    if how == "sum":
        return sum(vals)
    if how == "max":
        return max(vals)
    if how == "min":
        return min(vals)
    return sum(vals) / len(vals)


def _how(ql, metric):
    if re.search(r"\b(average|avg|mean|typical)\b", ql):
        return "mean"
    if re.search(r"\b(total|sum|combined)\b", ql):
        return "sum"
    if re.search(r"\b(most|highest|max(?:imum)?|wettest|warmest|hottest|windiest|sunniest|cloudiest|strongest)\b", ql):
        return "sum" if metric == "precipitation_sum" else "max"
    if re.search(r"\b(least|lowest|min(?:imum)?|coldest)\b", ql):
        return "min"
    return "sum" if metric == "precipitation_sum" else "mean"


def respond(q: str, con=None) -> dict:
    con = con or P.connect()
    ql = q.lower()
    regs = geo.regions()
    flags = []
    caveat = STANDING

    metric = "temperature_2m_mean"
    var_key = "temperature_2m"
    for pat, mkey in METRIC_RULES:
        if re.search(pat, ql):
            metric = mkey
            var_key = mkey.rsplit("_", 1)[0]
            break
    for pat, vkey in VAR_RULES:
        if re.search(pat, ql):
            var_key = vkey
            break
    info = metric_info(metric)
    unit = info["unit"]
    label = info["label"]
    as_of = parse_as_of(ql)
    dates = parse_dates(ql)
    regions_found = find_regions(ql)
    if any(r.startswith("SK") for r in regions_found):
        caveat += " " + SIKKIM_NOTE

    def done(lines, rows=None, kind="agent", extra=None):
        out = "\n".join(lines)
        if flags:
            out += "\n\nFlags on rows used: " + ", ".join(f"{f['flag']} x{f['rows']}" for f in flags)
        result = {"question": q, "answer": out + "\n\nCaveat: " + caveat, "rows": rows or [], "flags": flags,
                  "caveat": caveat, "kind": kind, "mode": "rule-based", "metric": metric, "metric_label": label,
                  "as_of": as_of, "regions": regions_found}
        if extra:
            result.update(extra)
        return result

    # ---- 1. Point query (coordinates in the question) -------------------------------
    m = re.search(r"(-?\d{1,2}\.\d+)\s*[,\s]\s*(-?\d{1,3}\.\d+)", ql)
    if m:
        lat, lon = float(m.group(1)), float(m.group(2))
        day = dates[0] if dates else date(2026, 12, 10)
        hm = re.search(r"\b(\d{1,2}):(\d{2})\b", ql)
        hh, mm = (int(hm.group(1)), int(hm.group(2))) if hm else (6, 0)
        ts = f"{day.isoformat()}T{hh:02d}:{mm:02d}"
        kind_pt = "forecast" if re.search(r"\b(forecast|predicted|model)\b", ql) else "actual"
        issue = None
        if kind_pt == "forecast":
            import math
            la0, lo0 = round(math.floor(lat / C.STEP) * C.STEP, 4), round(math.floor(lon / C.STEP) * C.STEP, 4)
            row = con.execute("SELECT MAX(issue_ts) FROM silver_grid WHERE lat=? AND lon=? AND variable=? "
                              "AND valid_ts=? AND product='IFS025_RUN'", (la0, lo0, var_key, ts)).fetchone()
            issue = row[0] if row else None
        try:
            pt = Q.point(con, lat, lon, var_key, ts, kind_pt, issue)
        except LookupError as e:
            return done([f"No data for that point/time: {e}.",
                         "The loaded grid covers all districts and the states of Goa, Tripura, Maharashtra and Sikkim."])
        rid = pt.get("region")
        name = regs.get(rid, {}).get("name") if rid else None
        src = pt["nodes"][0]["product"] if pt["nodes"] else "?"
        lines = [f"{lat:.4f} N, {lon:.4f} E at {ts} UTC: {pt['value']:.2f} {pt['unit']} ({VAR_LABEL[var_key]})"]
        if name:
            lines.append(f"Region: {name} ({rid}). Interpolated from the 4 surrounding 0.25 deg grid nodes ({src}).")
        else:
            lines.append(f"Point is inside the loaded grid but outside the mapped regions. Nearest nodes used {src}.")
        if kind_pt == "forecast" and issue:
            lines.append(f"Forecast run: {issue}.")
        pt_row = {"value": round(pt["value"], 3), "unit": pt["unit"], "variable": var_key, "valid_ts": ts,
                  "region_id": rid, "region": name, "product": src, "kind": kind_pt, "issue_ts": issue}
        return done(lines, [pt_row], kind="point", extra={"point": pt_row})

    # ---- 2. Forecast vs reanalysis (verification) -----------------------------------
    has_forecast_word = bool(re.search(r"\b(forecast\w*|predict\w*|model)\b", ql))
    if has_forecast_word and re.search(r"\b(compare|comparison|versus|vs\.?|error|skill|mae|rmse|bias|accura\w*|how good)\b", ql):
        want = regions_found or list(C.STATES)
        rows = [r for r in Q.verification(con, metric) if r["region"] in want]
        if not rows:
            return done([f"No forecast/reanalysis pairs exist for {metric} on those regions."])
        acc = {}
        for r in rows:
            a = acc.setdefault(r["lead_days"], {"n": 0, "bias": 0.0, "mae": 0.0, "se": 0.0})
            a["n"] += r["n"]
            a["bias"] += r["bias"] * r["n"]
            a["mae"] += r["mae"] * r["n"]
            a["se"] += r["rmse"] ** 2 * r["n"]
        scope = ", ".join(regs[r]["name"] for r in want) if regions_found else "state areas (all 4 states)"
        lines = [f"Forecast vs reanalysis (ERA5) for {label} over {scope}:"]
        out_rows = []
        for lead, a in sorted(acc.items()):
            bias, mae, rmse = a["bias"] / a["n"], a["mae"] / a["n"], (a["se"] / a["n"]) ** 0.5
            lines.append(f"  Lead {lead} day(s): MAE {mae:.2f} {unit}, bias {bias:+.2f}, RMSE {rmse:.2f} (n={a['n']})")
            out_rows.append({"lead_days": lead, "n": a["n"], "bias": round(bias, 2), "mae": round(mae, 2),
                             "rmse": round(rmse, 2), "unit": unit})
        lines.append("This is forecast-versus-reanalysis error (both are model products), not error against weather stations.")
        return done(lines, out_rows, kind="verification", extra={"table": out_rows})

    # ---- 3. Forecast for a date ------------------------------------------------------
    if has_forecast_word and not re.search(r"\b(what happened|actual|observed|reanalysis)\b", ql):
        days = dates or [WINDOW[1] + timedelta(days=1)]
        want = regions_found or list(C.STATES)
        lines, out_rows = [], []
        for rid in want:
            for d in days:
                f = Q.latest_forecast(con, rid, metric, d.isoformat(), as_of)
                if not f:
                    lines.append(f"No forecast covers {regs[rid]['name']} on {d.isoformat()} "
                                 f"(runs reach about 3 days ahead; partial days are excluded).")
                    continue
                lines.append(f"Forecast for {regs[rid]['name']} on {d.isoformat()}: {f['value']:.2f} {unit} ({label}) "
                             f"from the {f['issue_ts']} run, lead {f['lead_days']} day(s), known {f['known_ts']}, "
                             f"flag {f['flag']}.")
                out_rows.append({"region_id": rid, "region": regs[rid]["name"], "date": d.isoformat(),
                                 "metric": metric, "value": round(f["value"], 3), "unit": unit,
                                 "issue_ts": f["issue_ts"], "lead_days": f["lead_days"], "known_ts": f["known_ts"],
                                 "flag": f["flag"]})
                flags.extend({"flag": x, "rows": 1} for x in str(f["flag"]).split("|") if x and x != "OK")
        return done(lines, out_rows, kind="forecast")

    # ---- 4. Daily actuals: ranking across regions or per-region values ---------------
    d0, d1 = (dates[0].isoformat(), dates[-1].isoformat()) if dates else (WINDOW[0].isoformat(), WINDOW[1].isoformat())
    rank_words = r"\b(which|highest|most|wettest|warmest|coldest|hottest|windiest|sunniest|cloudiest|lowest|compare|comparison|rank\w*|across)\b"
    if not regions_found and re.search(rank_words, ql):
        ids = [rid for rid, r in regs.items() if r["level"] == ("district" if re.search(r"\bdistricts?\b", ql) else "state")]
        how = _how(ql, metric)
        drows = _daily(con, ids, metric, d0, d1, as_of)
        per = []
        for rid in ids:
            rs = [r for r in drows if r["region_id"] == rid and r["value"] is not None]
            if not rs:
                continue
            per.append({"region_id": rid, "name": regs[rid]["name"], "value": _agg_value([r["value"] for r in rs], how),
                        "n": len(rs), "rows": rs})
        per.sort(key=lambda x: x["value"], reverse=True)
        how_txt = {"sum": "total", "mean": "average", "max": "highest daily", "min": "lowest daily"}[how]
        if not per:
            return done([f"No valid {label} data in {d0}..{d1}" + (f" as of {as_of}." if as_of else ".")])
        top = per[0]
        lines = [f"{top['name']} ranked first for {how_txt} {label} over {d0} to {d1}: {top['value']:.2f} {unit}"]
        if top["region_id"].startswith("SK"):
            lines.append("Note: " + SIKKIM_NOTE)
        level_txt = "district" if re.search(r"\bdistricts?\b", ql) else "state"
        for p in per[:6]:
            lines.append(f"  {p['name']}: {p['value']:.2f} {unit}")
        if len(per) > 6:
            lines.append(f"  ... and {len(per) - 6} more {level_txt}(s)")
        all_rows = [r for p in per for r in p["rows"]]
        flags = _flag_summary(all_rows)
        out_rows = [{"region_id": p["region_id"], "region": p["name"], "metric": metric, "value": round(p["value"], 2),
                     "unit": unit, "how": how_txt, "date_from": d0, "date_to": d1, "n_days": p["n"]} for p in per]
        return done(lines, out_rows, kind="ranking", extra={"table": out_rows})

    want = regions_found or list(C.STATES)
    drows = _daily(con, want, metric, d0, d1, as_of)
    if not drows:
        lines = [f"No {label} data for {', '.join(regs[r]['name'] for r in want)} between {d0} and {d1}"
                 + (f" as of {as_of}." if as_of else ".")]
        if as_of:
            known = con.execute("SELECT MAX(known_ts) FROM gold_actual_daily").fetchone()[0]
            if known:
                lines.append(f"Reanalysis (ERA5) for this period only became known at {known}; try a forecast question "
                             "or a later as-of time.")
        return done(lines)
    by_region = {}
    for r in drows:
        by_region.setdefault(r["region_id"], []).append(r)
    agg_ask = re.search(r"\b(average|avg|mean|total|sum)\b", ql) and (d1 != d0)
    lines, out_rows = [], []
    all_rows = [r for r in drows if r["value"] is not None]
    flags = _flag_summary(all_rows)
    show_prov = bool(re.search(r"\b(source|where|provenance|known|version|flag|quality|reliab\w*)\b", ql))
    for rid in want:
        rs = [r for r in by_region.get(rid, []) if r["value"] is not None]
        if not rs:
            lines.append(f"No valid {label} data for {regs[rid]['name']} between {d0} and {d1}"
                         + (f" as of {as_of}." if as_of else "."))
            continue
        if agg_ask and len(rs) > 1:
            how = "sum" if re.search(r"\b(total|sum)\b", ql) else "mean"
            v = _agg_value([r["value"] for r in rs], how)
            lines.append(f"{regs[rid]['name']}: {'total' if how == 'sum' else 'average'} {label} = {v:.2f} {unit} "
                         f"over {len(rs)} day(s), {rs[0]['date']} to {rs[-1]['date']}")
            out_rows.append({"region_id": rid, "region": regs[rid]["name"], "metric": metric, "value": round(v, 2),
                             "unit": unit, "how": how, "n_days": len(rs), "date_from": rs[0]["date"],
                             "date_to": rs[-1]["date"]})
        else:
            for r in rs[:14]:
                extra = ""
                if show_prov:
                    extra = f" [{r['product']}, known {r['known_ts']}, v{r['version_no']}, flag {r['flag']}]"
                lines.append(f"{regs[rid]['name']} {r['date']}: {r['value']:.2f} {unit} ({label}){extra}")
                out_rows.append({"region_id": rid, "region": regs[rid]["name"], "date": r["date"], "metric": metric,
                                 "value": round(r["value"], 2), "unit": unit, "product": r["product"],
                                 "known_ts": r["known_ts"], "flag": r["flag"], "version_no": r["version_no"]})
            if len(rs) > 14:
                lines.append(f"  ... and {len(rs) - 14} more day(s)")
    if as_of:
        lines.append(f"As-of replay: only data known by {as_of} is used.")
    return done(lines, out_rows, kind="values", extra={"table": out_rows})


def answer(q: str, con=None) -> str:
    return respond(q, con)["answer"]
