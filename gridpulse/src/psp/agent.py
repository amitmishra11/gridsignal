"""Small deterministic Q&A agent over the gold layer (no LLM / API key needed).

It parses the question into an intent (state, date or date range, metric, aggregate/rank),
answers from gold_state_daily only, and always appends the quality flags of the rows it used
plus the standing limitations. Swap `parse()` for an LLM tool call if desired: `respond()` is the tool.
"""
import re
from datetime import date, timedelta

from . import config as C
from .pipeline import connect

# Ordered: first match wins. "peak demand met" must hit peak before demand/met.
METRICS = [
    (r"\b(short\w*|deficit|unmet)\b", "energy_shortage_mu", "energy shortage / shortfall (MU)"),
    (r"\b(peak|max(?:imum)?\s+demand)\b", "max_demand_met_mw", "max demand met (MW)"),
    (r"\b(required|requirement|demand)\b", "energy_required_mu", "energy required (MU)"),
    (r"\b(supplied|supply|met|energy\s+met)\b", "energy_met_mu", "energy supplied / met (MU)"),
]
DEFAULT_METRIC = ("energy_required_mu", "energy required (MU)")
STANDING = ("Energy required is derived (met + shortage). Energy shortage is reported as 0.0 MU on every state-day in this "
            "window, so energy required equals energy met and is a lower bound on true demand. "
            "Data are 7 days, 5 states, from Grid-India Daily PSP reports.")
FLAG_COLS = ("quality_flag", "quality_notes", "source_type")


def _expand(y, mth, a, b):
    out = []
    try:
        if b < a:
            a, b = b, a
        d = date(y, mth, a)
        while d <= date(y, mth, b) and len(out) < 31:
            out.append(d)
            d += timedelta(days=1)
    except ValueError:
        pass
    return out


def parse_dates(ql: str):
    days = set()
    for m in re.finditer(r"\b(2025-11-\d{2})\b", ql):
        try:
            days.add(date.fromisoformat(m.group(1)))
        except ValueError:
            pass
    # "17-20 nov", "17 to 20 November 2025", "21 nov", "between 17 and 20 nov"
    for m in re.finditer(r"\b(\d{1,2})(?:st|nd|rd|th)?(?:\s*(?:-|\u2013|\u2014|to|through|thru|and|,)\s*(\d{1,2})(?:st|nd|rd|th)?)?"
                         r"\s*(?:of\s+)?nov(?:ember)?(?:\s+2025)?\b", ql):
        a = int(m.group(1))
        b = int(m.group(2) or a)
        days.update(_expand(2025, 11, a, b))
    # "nov 17", "november 17-20"
    for m in re.finditer(r"\bnov(?:ember)?\s+(\d{1,2})(?:st|nd|rd|th)?(?:\s*(?:-|\u2013|\u2014|to|through)\s*(\d{1,2})(?:st|nd|rd|th)?)?\b", ql):
        a = int(m.group(1))
        b = int(m.group(2) or a)
        days.update(_expand(2025, 11, a, b))
    return sorted(days)


def parse_metric(ql: str):
    for pat, col, label in METRICS:
        if re.search(pat, ql):
            return col, label
    return DEFAULT_METRIC


def parse_agg(ql: str):
    if re.search(r"\b(average|avg|mean)\b", ql):
        base = "avg"
    elif re.search(r"\b(total|sum|combined)\b", ql):
        base = "sum"
    elif re.search(r"\b(highest|max(?:imum)?|most|largest|top|best)\b", ql):
        base = "max"
    elif re.search(r"\b(lowest|min(?:imum)?|least|smallest)\b", ql):
        base = "min"
    else:
        base = None
    rank = bool(re.search(r"\b(which|compare|comparison|rank\w*|across|versus|vs\.?|by state|per state)\b", ql))
    return base, rank


def parse(q: str):
    """Backwards-compatible parse: (states, dates, (column, label), agg)."""
    ql = q.lower()
    states = [c for c, n in C.STATES.items() if n.lower() in ql or re.search(rf"\b{c.lower()}\b", ql)]
    dates = parse_dates(ql)
    metric = parse_metric(ql)
    agg, _ = parse_agg(ql)
    return states, dates, metric, agg


def respond(q: str, con=None) -> dict:
    con = con or connect()
    ql = q.lower()
    states = [c for c, n in C.STATES.items() if n.lower() in ql or re.search(rf"\b{c.lower()}\b", ql)]
    states = states or list(C.STATES)
    dates = parse_dates(ql)
    col, label = parse_metric(ql)
    agg, rank = parse_agg(ql)

    sql = (f"SELECT state_code, state_name, data_date, {col} AS value, quality_flag, quality_notes, source_type, "
           f"energy_met_mu, energy_shortage_mu, energy_required_mu FROM gold_state_daily "
           f"WHERE state_code IN ({','.join('?' * len(states))})")
    args = list(states)
    if dates:
        sql += f" AND data_date IN ({','.join('?' * len(dates))})"
        args += [d.isoformat() for d in dates]
    rows = [dict(r) for r in con.execute(sql + " ORDER BY state_name, data_date", args)]
    usable = [r for r in rows if r["value"] is not None]
    missing = [r for r in rows if r["value"] is None]
    used = []
    lines = []

    # "Which days had a shortfall?" -> list days with reported shortage > 0; all zero is a valid answer.
    shortfall_days = (col == "energy_shortage_mu" and agg is None
                      and bool(re.search(r"\b(days?|dates?|when|occured|occurred|happened)\b", ql)))

    if shortfall_days:
        hits = [r for r in usable if (r["value"] or 0) > 0]
        if hits:
            lines.append(f"{len(hits)} state-day(s) reported an energy shortage above 0 MU:")
            lines += [f"{r['state_name']} {r['data_date']}: {label} = {round(r['value'], 2)}" for r in hits]
            used = hits
        else:
            top = sorted(usable, key=lambda r: -(r["value"] or 0))[:3]
            lines.append("No state-day in the loaded window reported an energy shortage above 0 MU. "
                         "Energy shortage is 0.0 MU on every selected row.")
            if top:
                lines.append("Example rows (all 0.0 MU): "
                             + ", ".join(f"{r['state_name']} {r['data_date']}" for r in top))
            used = top
    elif not usable:
        lines.append("No valid data matches that question in scope (Gujarat, Maharashtra, Karnataka, Goa, Tripura; "
                     "17-23 Nov 2025).")
        for r in missing[:10]:
            lines.append(f"  {r['state_name']} {r['data_date']}: MISSING - {r['quality_notes'] or 'no valid report'}")
        used = []
    elif agg in ("max", "min"):
        ext = (max if agg == "max" else min)(usable, key=lambda r: r["value"])
        lines.append(f"{agg.upper()} {label}: {round(ext['value'], 2)} - {ext['state_name']} on {ext['data_date']}")
        used = [ext]
    elif rank:
        how = agg or "avg"
        per = []
        for code, name in C.STATES.items():
            if code not in states:
                continue
            vals = [r["value"] for r in usable if r["state_code"] == code]
            if not vals:
                continue
            v = sum(vals) if how == "sum" else sum(vals) / len(vals)
            per.append((name, code, v, len(vals)))
        per.sort(key=lambda x: x[2], reverse=True)
        verb = {"avg": "average", "sum": "total"}.get(how, how)
        if per:
            top = per[0]
            if abs(per[0][2] - per[-1][2]) < 1e-9:
                lines.append(f"All {len(per)} states tie on {verb} {label}: {round(top[2], 2)} over {top[3]} day(s).")
            else:
                lines.append(f"{top[0]} has the highest {verb} {label}: {round(top[2], 2)} over {top[3]} day(s)")
            for name, _code, v, n in per:
                lines.append(f"  {name}: {round(v, 2)} ({verb} over {n} day(s))")
            used = [r for r in usable if r["state_code"] in {p[1] for p in per}]
    elif agg:
        for code in states:
            name = C.STATES[code]
            vals = [r["value"] for r in usable if r["state_code"] == code]
            if not vals:
                continue
            v = sum(vals) if agg == "sum" else sum(vals) / len(vals)
            lines.append(f"{name}: {'total' if agg == 'sum' else 'average'} {label} = {round(v, 2)} over {len(vals)} day(s)")
            used += [r for r in usable if r["state_code"] == code]
    else:
        shown = usable[:40]
        lines += [f"{r['state_name']} {r['data_date']}: {label} = {round(r['value'], 2)}" for r in shown]
        if len(usable) > len(shown):
            lines.append(f"... and {len(usable) - len(shown)} more rows")
        used = shown

    if missing and usable:
        for r in missing[:6]:
            lines.append(f"Note: {r['state_name']} {r['data_date']} is MISSING ({r['quality_notes'] or 'no valid report'}).")

    check = used or rows
    flag_rows = []
    seen = set()
    for r in check:
        if r["quality_flag"] != "OK":
            key = (r["state_name"], r["data_date"], r["quality_flag"])
            if key not in seen:
                seen.add(key)
                flag_rows.append({"state": r["state_name"], "date": r["data_date"],
                                  "flag": r["quality_flag"], "notes": r["quality_notes"]})
    out = "\n".join(lines)
    if flag_rows:
        out += "\n\nQuality flags on rows used:\n- " + "\n- ".join(
            f"{f['state']} {f['date']}: {f['flag']}" for f in flag_rows)

    rows_out = [{"state_code": r["state_code"], "state": r["state_name"], "date": r["data_date"],
                 "metric": col, "label": label, "value": round(r["value"], 3) if r["value"] is not None else None,
                 "quality_flag": r["quality_flag"], "source_type": r["source_type"]} for r in check]
    return {"question": q, "answer": out + "\n\nCaveat: " + STANDING, "rows": rows_out[:60],
            "flags": flag_rows, "caveat": STANDING, "kind": "agent", "mode": "rule-based",
            "metric": col, "agg": agg or ("list" if not shortfall_days else "shortfall_days")}


def answer(q: str, con=None) -> str:
    return respond(q, con)["answer"]
