import csv
import shutil
from pathlib import Path

import pytest

from psp import config as C
from psp import pipeline as P
from psp.agent import answer
from psp.parsers import parse_xls, parse_pdf

RAW = C.SAMPLES_DIR / "raw"


@pytest.fixture()
def env(tmp_path, monkeypatch):
    monkeypatch.setattr(C, "BRONZE_DIR", tmp_path / "bronze")
    inbox = tmp_path / "inbox"
    shutil.copytree(C.SAMPLES_DIR, inbox)
    return inbox, tmp_path / "t.db"


def test_xls_and_pdf_agree_within_rounding():
    x = {r["state"]: r for r in parse_xls(RAW / "18.11.25_NLDC_PSP_285.xls").rows}
    p = {r["state"]: r for r in parse_pdf(RAW / "18.11.25_NLDC_PSP_969.pdf").rows}
    assert x["Maharashtra"]["values"][2] == "524.7"
    for s in ("Maharashtra", "Goa", "Tripura"):
        assert abs(float(x[s]["values"][2]) - float(p[s]["values"][2])) <= 0.06


def test_data_date_is_previous_day():
    assert str(parse_xls(RAW / "18.11.25_NLDC_PSP_285.xls").data_date) == "2025-11-18"


def test_full_load_and_rerun_is_idempotent(env):
    inbox, db = env
    a = P.run(inbox, db)
    b = P.run(inbox, db)
    assert a["gold_rows"] == 35 and a["files_failed"] == 0
    assert b["files_new"] == 0 and b["gold_updated"] == 0 and b["gold_inserted"] == 0
    assert a["fingerprint"] == b["fingerprint"]
    con = P.connect(db)
    assert con.execute("SELECT COUNT(*) FROM gold_state_daily WHERE quality_flag='MISSING'").fetchone()[0] == 0
    assert con.execute("SELECT COUNT(*) FROM bronze_file").fetchone()[0] == 14


def test_pdf_fallback_then_xls_upgrade(env):
    inbox, db = env
    (inbox / "raw" / "20.11.25_NLDC_PSP_467.xls").rename(inbox / "20.xls.hold")
    P.run(inbox, db)
    con = P.connect(db)
    r = con.execute("SELECT * FROM gold_state_daily WHERE state_code='TR' AND data_date='2025-11-20'").fetchone()
    assert r["quality_flag"] == "FALLBACK_PDF"
    (inbox / "20.xls.hold").rename(inbox / "raw" / "20.11.25_NLDC_PSP_467.xls")
    P.run(inbox, db)
    r = con.execute("SELECT * FROM gold_state_daily WHERE state_code='TR' AND data_date='2025-11-20'").fetchone()
    assert r["source_type"].endswith("XLS") and r["version_no"] == 2


def test_corrupt_file_is_quarantined_not_fatal(env):
    inbox, db = env
    (inbox / "raw" / "19.11.25_NLDC_PSP_BAD.xls").write_bytes(b"junk")
    s = P.run(inbox, db)
    assert s["files_failed"] == 1 and s["gold_rows"] == 35


def test_correction_wins_and_is_logged(env, tmp_path):
    from psp.demo import make_correction
    corr = make_correction(tmp_path / "18.11.25_NLDC_PSP_corrected.xlsx")
    inbox, db = env
    P.run(inbox, db)
    shutil.copy2(corr, inbox / "raw" / corr.name)
    with open(inbox / "manifest.csv", "a", newline="", encoding="utf-8") as f:
        csv.writer(f).writerow([corr.name, "GRID_INDIA", "GRIDINDIA_PSP_XLS", "2025-11-25T12:00:00", "x", ""])
    P.run(inbox, db)
    con = P.connect(db)
    r = con.execute("SELECT * FROM gold_state_daily WHERE state_code='MH' AND data_date='2025-11-18'").fetchone()
    assert r["energy_met_mu"] == 531.2 and "REVISED" in r["quality_flag"] and r["version_no"] == 2
    log = con.execute("SELECT change_type FROM gold_change_log WHERE state_code='MH' AND data_date='2025-11-18' ORDER BY change_id").fetchall()
    assert [x[0] for x in log] == ["INSERT", "CORRECTION"]


def test_agent_reports_caveats(env, monkeypatch):
    inbox, db = env
    P.run(inbox, db)
    out = answer("What was the energy required in Goa on 21 Nov 2025?", P.connect(db))
    assert "Goa 2025-11-21" in out and "LATE_ARRIVAL" in out and "Caveat" in out

