"""Example analytical queries on the gold layer; writes docs/example_results.md."""
import statistics
from pathlib import Path

from . import config as C
from .pipeline import connect

CAVEATS = """
**Read these results with the following limits in mind**
- *Energy required* is **derived** (`energy_met + energy_shortage`); the source never publishes it directly.
- States report an energy shortage of 0.0 MU on **every** state-day in this window (35 of 35, checked against the XLS and
  PDF source rows), so `shortfall_pct` is 0.0 and the derived `energy_required_mu` is a **lower bound** on unmet demand
  (load-shedding and distribution-level outages are not captured; figures are telemetered at the transmission level).
- Values are SCADA/RLDC-reported with no audit trail; the PDF fallback is rounded to 0.1 MU.
- Seven days, five states: patterns here are illustrations, not seasonal conclusions.
"""


def _md(rows, headers):
    out = ["| " + " | ".join(headers) + " |", "|" + "---|" * len(headers)]
    out += ["| " + " | ".join("" if v is None else str(v) for v in r) + " |" for r in rows]
    return "\n".join(out)


def build_report(con=None) -> str:
    con = con or connect()
    q = lambda sql, *a: [tuple(r) for r in con.execute(sql, a)]
    parts = ["# Example analytical results (generated)\n"]

    daily = q("SELECT data_date,state_code,energy_met_mu,energy_shortage_mu,energy_required_mu,shortfall_pct,quality_flag "
              "FROM gold_state_daily ORDER BY state_code,data_date")
    parts += ["## 1. Daily gold table\n", _md(daily, ["date", "state", "met MU", "shortage MU", "required MU", "shortfall %", "quality"]), ""]

    summ = q("SELECT state_name, ROUND(AVG(energy_required_mu),2), ROUND(SUM(energy_required_mu),1), ROUND(SUM(energy_shortage_mu),2), "
             "ROUND(MAX(max_demand_met_mw),0), ROUND(AVG(load_factor),3), COUNT(energy_met_mu) FROM gold_state_daily GROUP BY state_code")
    parts += ["## 2. Seven-day profile per state\n",
              _md(summ, ["state", "avg required MU/day", "total required MU", "total shortage MU", "peak demand met MW", "avg load factor", "days with data"]), ""]

    share = q("SELECT state_name, ROUND(100.0*SUM(energy_required_mu)/(SELECT SUM(energy_required_mu) FROM gold_state_daily),1) "
              "FROM gold_state_daily GROUP BY state_code")
    parts += ["## 3. Share of the five-state total\n", _md(share, ["state", "% of required energy"]), ""]

    wk = q("SELECT state_name, CASE WHEN CAST(strftime('%w',data_date) AS INT) IN (0,6) THEN 'weekend' ELSE 'weekday' END k, "
           "ROUND(AVG(energy_required_mu),2) FROM gold_state_daily WHERE energy_required_mu IS NOT NULL GROUP BY 1,2 ORDER BY 1,2")
    parts += ["## 4. Weekday vs weekend (Sat/Sun = 22-23 Nov)\n", _md(wk, ["state", "day type", "avg required MU"]), ""]

    swing = []
    for code in C.STATES:
        v = [r[0] for r in q("SELECT energy_required_mu FROM gold_state_daily WHERE state_code=? AND energy_required_mu IS NOT NULL ORDER BY data_date", code)]
        if len(v) > 1:
            swing.append((C.STATES[code], round(100 * (max(v) - min(v)) / statistics.mean(v), 1)))
    parts += ["## 5. Day-to-day variability (max-min as % of mean)\n", _md(swing, ["state", "range %"]), ""]

    prov = q("SELECT source_type, quality_flag, COUNT(*) FROM gold_state_daily GROUP BY 1,2 ORDER BY 3 DESC")
    parts += ["## 6. Provenance and quality mix of the gold table\n", _md(prov, ["selected source", "quality flag", "rows"]), "", CAVEATS]
    return "\n".join(parts)


def write_report(path: Path = C.ROOT / "docs" / "example_results.md"):
    path.parent.mkdir(exist_ok=True)
    path.write_text(build_report(), encoding="utf-8")
    return path

