"""GridPulse web API + static UI.  Run: python -m psp.api  (http://127.0.0.1:8001)"""
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from . import config as C, pipeline as P, agent

WEB = Path(__file__).resolve().parents[2] / "web"
app = FastAPI(title="GridPulse API")


def _rows(sql, args=()):
    con = P.connect()
    try:
        return [dict(r) for r in con.execute(sql, args)]
    finally:
        con.close()


@app.get("/api/states")
def states():
    return _rows("SELECT state_code, state_name, COUNT(*) days, MIN(data_date) first_date, MAX(data_date) last_date "
                 "FROM gold_state_daily GROUP BY state_code, state_name ORDER BY state_name")


@app.get("/api/daily")
def daily(state: str | None = None):
    sql = "SELECT * FROM gold_state_daily"
    args = ()
    if state:
        sql += " WHERE state_code=?"
        args = (state.upper(),)
    return _rows(sql + " ORDER BY state_code, data_date", args)


@app.get("/api/summary")
def summary():
    return _rows("SELECT state_code, state_name, ROUND(SUM(energy_met_mu),2) energy_met_mu, "
                 "ROUND(SUM(energy_shortage_mu),2) energy_shortage_mu, ROUND(MAX(max_demand_met_mw),1) peak_mw, "
                 "ROUND(AVG(shortfall_pct),3) avg_shortfall_pct, SUM(quality_flag!='OK') flagged_days "
                 "FROM gold_state_daily GROUP BY state_code, state_name ORDER BY energy_met_mu DESC")


@app.get("/api/quality")
def quality():
    return _rows("SELECT * FROM dq_result ORDER BY severity, state_code, data_date")


@app.get("/api/changes")
def changes(limit: int = 200):
    return _rows("SELECT * FROM gold_change_log ORDER BY change_id DESC LIMIT ?", (min(limit, 1000),))


@app.get("/api/ask")
def ask(q: str):
    if not q.strip():
        raise HTTPException(400, "empty question")
    return {"question": q, "answer": agent.answer(q)}


app.mount("/", StaticFiles(directory=WEB, html=True), name="web")

if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="127.0.0.1", port=8001)
