import argparse
import json

from . import config as C, pipeline as P, query as Q


def main(argv=None):
    ap = argparse.ArgumentParser(prog="wx")
    sp = ap.add_subparsers(dest="cmd", required=True)
    sp.add_parser("demo")
    sp.add_parser("run")
    sp.add_parser("report")
    sp.add_parser("export", help="write the warehouse to Parquet (needs duckdb)")
    q = sp.add_parser("ask", help="ask the weather agent a question")
    q.add_argument("question")
    a = sp.add_parser("acquire")
    a.add_argument("--era5", nargs=2, metavar=("START", "END"))
    a.add_argument("--runs", nargs=2, metavar=("FIRST", "LAST"), help="00 UTC runs, e.g. 2026-12-05T00:00 2026-12-13T00:00")
    q = sp.add_parser("point")
    q.add_argument("lat", type=float)
    q.add_argument("lon", type=float)
    q.add_argument("variable")
    q.add_argument("valid_ts", help="UTC, e.g. 2026-12-10T06:00")
    args = ap.parse_args(argv)
    if args.cmd == "demo":
        from . import demo
        demo.main()
    elif args.cmd == "run":
        print(P.run())
    elif args.cmd == "report":
        from . import analysis
        print("wrote", analysis.write_report())
    elif args.cmd == "export":
        from . import export
        print("wrote", export.to_parquet())
    elif args.cmd == "ask":
        from .agent import answer
        print(answer(args.question))
    elif args.cmd == "acquire":
        from . import acquire
        acquire.main(args.era5, args.runs)
    elif args.cmd == "point":
        con = P.connect()
        print(json.dumps(Q.point(con, args.lat, args.lon, args.variable, args.valid_ts), indent=2))
    return 0
