"""CLI:  python -m psp <command>   (run from assignment-1-power-data/src or with PYTHONPATH=src)"""
import argparse
import sys
from datetime import date
from pathlib import Path

from . import config as C


def main(argv=None):
    ap = argparse.ArgumentParser(prog="psp")
    sub = ap.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("run", help="ingest an inbox (dir with raw files + manifest.csv) and rebuild gold")
    r.add_argument("--inbox", default=str(C.SAMPLES_DIR)); r.add_argument("--db", default=str(C.DB_PATH))
    sub.add_parser("report", help="write docs/example_results.md")
    sub.add_parser("export", help="write the warehouse to Parquet (needs duckdb)")
    a = sub.add_parser("ask", help="ask the agent"); a.add_argument("question")
    q = sub.add_parser("acquire", help="download from Grid-India (needs internet)")
    q.add_argument("--out", default=str(C.ROOT / "data" / "incoming"))
    q.add_argument("--start", default=C.WINDOW_START.isoformat()); q.add_argument("--end", default=C.WINDOW_END.isoformat())
    sub.add_parser("demo", help="full reproducible demo: rerun, late files, failure, correction")
    args = ap.parse_args(argv)

    if args.cmd == "run":
        from .pipeline import run
        print(run(Path(args.inbox), Path(args.db)))
    elif args.cmd == "report":
        from .analysis import write_report
        print("wrote", write_report())
    elif args.cmd == "export":
        from .export import to_parquet
        print("wrote", to_parquet())
    elif args.cmd == "ask":
        from .agent import answer
        print(answer(args.question))
    elif args.cmd == "acquire":
        from .acquire import acquire
        print(acquire(Path(args.out), date.fromisoformat(args.start), date.fromisoformat(args.end)), "files listed")
    elif args.cmd == "demo":
        from .demo import main as demo
        demo()


if __name__ == "__main__":
    sys.exit(main())
