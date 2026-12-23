"""Small deterministic Q&A agent over the gold layer (no LLM / API key needed).

It parses the question into an intent (state, date or range, metric), answers from
gold_state_daily only, and always appends the quality flags of the rows it used plus the
standing limitations. Swap `parse()` for an LLM tool-call if desired: `answer()` is the tool.
"""
import re
from datetime import date

from . import config as C
from .pipeline import connect

METRICS = {
    "shortage": ("energy_shortage_mu", "energy shortage (MU)"),
    "shortfall": ("energy_shortage_mu", "energy shortage (MU)"),
    "required": ("energy_required_mu", "energy required (MU)"),
    "demand": ("energy_required_mu", "energy required (MU)"),
    "supplied": ("energy_met_mu", "energy supplied/met (MU)"),
    "met": ("energy_met_mu", "energy supplied/met (MU)"),
    "supply": ("energy_met_mu", "energy supplied/met (MU)"),
    "peak": ("max_demand_met_mw", "max demand met (MW)"),
}
STANDING = ("Energy required is derived (met + shortage). Reported shortage is near-zero for these states, so it is a lower bound "
            "on unmet demand. Data are 7 days, 5 states, from Grid-India Daily PSP reports.")


def parse(q: str):
    ql = q.lower()
    states = [c for c, n in C.STATES.items() if n.lower() in ql or re.search(rf"\b{c.lower()}\b", ql)]
    dates = []
    for m in re.finditer(r"(\d{1,2})(?:st|nd|rd|th)?\s+(?:of\s+)?nov(?:ember)?(?:\s+2025)?|(2025-11-\d{2})", ql):
        dates.append(date(2025, 11, int(m.group(1))) if m.group(1) else date.fromisoformat(m.group(2)))
    metric = next((v for k, v in METRICS.items() if k in ql), METRICS["required"])
    agg = "max" if re.search(r"highest|max|most|peak day", ql) else "min" if re.search(r"lowest|min|least", ql) else \
          "sum" if re.search(r"total|sum", ql) else "avg" if re.search(r"average|avg|mean", ql) else None
    return states, dates, metric, agg


def answer(q: str, con=None) -> str:
    con = con or connect()
    states, dates, (col, label), agg = parse(q)
    states = states or list(C.STATES)
    sql = f"SELECT state_name,data_date,{col},quality_flag,source_type FROM gold_state_daily WHERE state_code IN ({','.join('?' * len(states))})"
    args = list(states)
    if dates:
        sql += f" AND data_date IN ({','.join('?' * len(dates))})"
        args += [d.isoformat() for d in dates]
    rows = [dict(r) for r in con.execute(sql + " ORDER BY state_name,data_date", args)]
    if not rows:
        return "No data for that question in scope (Gujarat, Maharashtra, Karnataka, Goa, Tripura; 17-23 Nov 2025).\n\nCaveat: " + STANDING
    usable = [r for r in rows if r[col] is not None]
    lines = []
    if agg and usable:
        fn = {"max": max, "min": min}.get(agg)
        if fn:
            r = fn(usable, key=lambda r: r[col])
            lines.append(f"{agg.upper()} {label}: {r[col]} - {r['state_name']} on {r['data_date']}")
        else:
            for s in sorted({r["state_name"] for r in usable}):
                v = [r[col] for r in usable if r["state_name"] == s]
                lines.append(f"{s}: {'total' if agg == 'sum' else 'average'} {label} = {round(sum(v) / (1 if agg == 'sum' else len(v)), 2)} over {len(v)} days")
    else:
        lines += [f"{r['state_name']} {r['data_date']}: {label} = {r[col]}" for r in rows]
    notes = sorted({f"{r['state_name']} {r['data_date']}: {r['quality_flag']}" for r in rows if r["quality_flag"] != "OK"})
    out = "\n".join(lines)
    if notes:
        out += "\n\nQuality flags on rows used:\n- " + "\n- ".join(notes)
    return out + "\n\nCaveat: " + STANDING

