"""Parsers for the Grid-India Daily PSP report (.xls and .pdf).

Both return a ParsedReport with the *verbatim* rows of section C
("Power Supply Position in States") so bronze stays lossless.
"""
import re
from dataclasses import dataclass, field
from datetime import datetime, timedelta, date
from pathlib import Path

from .config import VALUE_COLUMNS


class ParseError(Exception):
    pass


@dataclass
class ParsedReport:
    data_date: date | None
    date_evidence: str
    rows: list = field(default_factory=list)  # [{"region","state","values":[str*7]}]


NUM = r"-?\d+(?:\.\d+)?|-"


def _filename_date(name: str) -> date | None:
    m = re.match(r"(\d{2})\.(\d{2})\.(\d{2})_", name)
    return datetime.strptime("".join(m.groups()), "%d%m%y").date() if m else None


def _sheet_rows(path: Path):
    """Return the MOP_E sheet as a list of lists of strings (xls or xlsx)."""
    if path.suffix.lower() == ".xls":
        import xlrd
        sh = xlrd.open_workbook(str(path)).sheet_by_name("MOP_E")
        return [[str(c).strip() for c in sh.row_values(i)] for i in range(sh.nrows)]
    import openpyxl
    ws = openpyxl.load_workbook(path, data_only=True)["MOP_E"]
    return [["" if c is None else str(c).strip() for c in r] for r in ws.iter_rows(values_only=True)]


def parse_xls(path: Path) -> ParsedReport:
    try:
        rows = _sheet_rows(path)
    except Exception as e:  # corrupt file, missing sheet ...
        raise ParseError(f"cannot open workbook: {e}") from e

    report_date = None
    for r in rows[:6]:
        if any("Date of Reporting" in c for c in r):
            raw = next((c for c in r if re.match(r"\d{1,2}-[A-Za-z]{3}-\d{4}", c)), None)
            if raw:
                report_date = datetime.strptime(raw, "%d-%b-%Y").date()
    if report_date is None:
        raise ParseError("Date of Reporting not found")
    # Sheet header says "Report for previous day": data date = reporting date - 1.
    data_date = report_date - timedelta(days=1)

    start = next((i for i, r in enumerate(rows) if any(c.startswith("C. Power Supply Position in States") for c in r)), None)
    if start is None:
        raise ParseError("section C not found (layout changed?)")
    header = " ".join(" ".join(r) for r in rows[start + 1:start + 4]).lower()
    for token in ("max.demand", "energy met", "shortage"):
        if token not in header:
            raise ParseError(f"section C header lacks '{token}' (layout changed?)")

    out = []
    for r in rows[start + 4:]:
        if any(c.startswith("D. Transnational") for c in r):
            break
        cells = [c for c in r if c != ""]
        if len(cells) < 8 or not all(re.fullmatch(NUM, c) for c in cells[-7:]):
            continue
        region = cells[-9] if len(cells) >= 9 else ""
        out.append({"region": region, "state": cells[-8], "values": cells[-7:]})
    if not out:
        raise ParseError("no state rows found")
    return ParsedReport(data_date, f"'Report for previous day', Date of Reporting={report_date}", out)


LINE_RE = re.compile(
    r"^(?:(NR|WR|SR|ER|NER)\s+)?([A-Za-z][A-Za-z&().\-_ ]*?)\s+((?:(?:%s)\s+){6}(?:%s))\s*$" % (NUM, NUM)
)


def parse_pdf(path: Path) -> ParsedReport:
    import sys
    vend = Path(__file__).resolve().parents[2] / "vendor"
    if vend.exists():
        sys.path.insert(0, str(vend))
    try:
        from pypdf import PdfReader
        pages = [p.extract_text() or "" for p in PdfReader(str(path)).pages]
    except Exception as e:
        raise ParseError(f"cannot read pdf: {e}") from e
    text = "\n".join(pages)
    m = re.search(r"Daily PSP Report for the date\s+(\d{2}\.\d{2}\.\d{4})", text)
    if not m:
        raise ParseError("'Daily PSP Report for the date' not found on cover page")
    data_date = datetime.strptime(m.group(1), "%d.%m.%Y").date()
    if "Power Supply Position in States" not in text:
        raise ParseError("section C not found (layout changed?)")
    out = []
    for line in text.splitlines():
        mm = LINE_RE.match(line.strip())
        if mm:
            out.append({"region": mm.group(1) or "", "state": mm.group(2).strip(), "values": mm.group(3).split()})
    if not out:
        raise ParseError("no state rows found")
    return ParsedReport(data_date, f"cover page: 'Daily PSP Report for the date {m.group(1)}'", out)


def parse_file(path: Path, report_type: str) -> ParsedReport:
    rep = parse_xls(path) if report_type.endswith("XLS") else parse_pdf(path)
    fd = _filename_date(path.name)
    if fd and rep.data_date and fd != rep.data_date:
        rep.date_evidence += f"; MISMATCH filename date {fd}"
    return rep


assert len(VALUE_COLUMNS) == 7
