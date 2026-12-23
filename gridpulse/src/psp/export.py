"""Optional export of the SQLite warehouse to Parquet files (needs `duckdb`; install from requirements.txt)."""
from pathlib import Path

from . import config as C

TABLES = ["silver_state_energy", "gold_state_daily", "gold_change_log", "dq_result"]


def to_parquet(out_dir=None):
    import duckdb
    out = Path(out_dir or C.WAREHOUSE_DIR / "parquet")
    out.mkdir(parents=True, exist_ok=True)
    con = duckdb.connect()
    con.execute("INSTALL sqlite; LOAD sqlite;")
    con.execute(f"ATTACH '{C.DB_PATH.as_posix()}' AS wh (TYPE sqlite, READ_ONLY)")
    for t in TABLES:
        con.execute(f"COPY (SELECT * FROM wh.{t}) TO '{(out / (t + '.parquet')).as_posix()}' (FORMAT parquet)")
    return out
