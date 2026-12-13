"""Spreadsheet parsing (XLSX, XLS, CSV) into raw string grids, one per sheet."""

import csv
from pathlib import Path

import pandas as pd

from app.processing.content import SheetTable
from app.processing.errors import CorruptedFileError

_ENGINES = {"xlsx": "openpyxl", "xls": "xlrd"}
_CSV_ENCODINGS = ("utf-8-sig", "cp1252", "latin-1")


def parse_spreadsheet(path: Path, file_type: str) -> list[SheetTable]:
    if file_type == "csv":
        tables = [SheetTable(name="csv", rows=_read_csv(path))]
    else:
        try:
            # header=None: header detection happens later, per sheet, in extraction.
            frames = pd.read_excel(path, sheet_name=None, header=None, dtype=object, engine=_ENGINES[file_type])
        except Exception as exc:  # openpyxl/xlrd raise many different exception types
            raise CorruptedFileError(f"Cannot read {file_type.upper()} workbook: {exc}") from exc
        tables = [SheetTable(name=str(name), rows=_to_rows(df)) for name, df in frames.items()]

    tables = [t for t in tables if t.rows]
    if not tables:
        raise CorruptedFileError("Spreadsheet contains no data")
    return tables


def _read_csv(path: Path) -> list[list[str]]:
    """Read with the csv module rather than pandas: invoice CSVs are often ragged
    (a key/value header block followed by a line-item table)."""
    for encoding in _CSV_ENCODINGS:
        try:
            with path.open(encoding=encoding, newline="") as fh:
                sample = fh.read(8192)
                fh.seek(0)
                try:
                    dialect = csv.Sniffer().sniff(sample, delimiters=",;\t|")
                except csv.Error:
                    dialect = csv.excel
                rows = [[cell.strip() for cell in row] for row in csv.reader(fh, dialect)]
            return [row for row in rows if any(row)]
        except UnicodeDecodeError:
            continue
        except csv.Error as exc:
            raise CorruptedFileError(f"Malformed CSV: {exc}") from exc
    raise CorruptedFileError("Cannot decode CSV with any supported encoding")


def _to_rows(df: pd.DataFrame) -> list[list[str]]:
    df = df.dropna(how="all").dropna(axis=1, how="all")
    rows = []
    for record in df.itertuples(index=False):
        cells = ["" if pd.isna(v) else _cell_to_str(v) for v in record]
        if any(cells):
            rows.append(cells)
    return rows


def _cell_to_str(value: object) -> str:
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    if isinstance(value, pd.Timestamp):
        return value.date().isoformat()
    if hasattr(value, "isoformat"):  # datetime.date / datetime.datetime
        return value.isoformat()[:10]
    return str(value).strip()
