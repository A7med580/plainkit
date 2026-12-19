"""Turn a real-world Excel sheet into clean records, and report what had to be fixed.

Sheets from clients and from scraped lead lists are messy in the same few ways:
a merged title row above the header, duplicate or empty header names, phone numbers
stored as floats, Arabic-Indic digits, blank rows, dates as dates. This module reads
the sheet and returns records plus a report of every change, so nothing is corrected
behind your back.
"""
from __future__ import annotations

import datetime as _datetime
import unicodedata
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Iterable, Mapping, Optional, Sequence

from .leads import to_ascii_digits

PHONE_HINTS = ("phone", "mobile", "whatsapp", "tel", "هاتف", "موبايل", "تليفون", "جوال", "رقم")
_EMPTY = (None, "")


class SheetError(Exception):
    """The workbook or the sheet could not be read."""


@dataclass(frozen=True)
class Fix:
    """One change the reader made, with the row (1-based) and column it made it in."""

    row: Optional[int]
    column: Optional[str]
    kind: str
    detail: str


@dataclass(frozen=True)
class SkippedRow:
    row: int
    reason: str


@dataclass
class SheetReport:
    sheet: str
    header_row: int
    columns: list[str] = field(default_factory=list)
    rows_read: int = 0
    records: int = 0
    fixes: list[Fix] = field(default_factory=list)
    skipped: list[SkippedRow] = field(default_factory=list)

    def counts(self) -> dict[str, int]:
        counts: dict[str, int] = {}
        for fix in self.fixes:
            counts[fix.kind] = counts.get(fix.kind, 0) + 1
        return counts

    def summary(self) -> str:
        if not self.fixes and not self.skipped:
            return f"{self.sheet}: {self.records} rows, nothing to fix"
        parts = [f"{self.sheet}: {self.records} of {self.rows_read} data rows kept"]
        counts = self.counts()
        if counts:
            parts.append("fixed " + ", ".join(f"{count} {kind}" for kind, count in sorted(counts.items())))
        if self.skipped:
            parts.append(f"skipped {len(self.skipped)} row" + ("s" if len(self.skipped) != 1 else ""))
        return "; ".join(parts)

    def lines(self) -> list[str]:
        """The report as text lines, ready to print or paste into a run log."""
        lines = [self.summary(), f"header on row {self.header_row}: {', '.join(self.columns)}"]
        lines += [f"row {fix.row}: {fix.kind} - {fix.detail}" for fix in self.fixes]
        lines += [f"row {skip.row}: skipped - {skip.reason}" for skip in self.skipped]
        return lines


@dataclass
class SheetResult:
    sheet: str
    records: list[dict[str, Any]]
    report: SheetReport

    def __len__(self) -> int:
        return len(self.records)


def read_sheet(
    path: str | Path,
    *,
    sheet: Optional[str | int] = None,
    header_row: Optional[int] = None,
    max_scan_rows: int = 10,
) -> SheetResult:
    """Read one sheet into clean records. ``header_row`` is 1-based when you know it."""
    openpyxl = _openpyxl()
    path = Path(path)
    if not path.exists():
        raise SheetError(f"no file at {path}")
    try:
        workbook = openpyxl.load_workbook(filename=str(path), data_only=True)
    except Exception as error:  # openpyxl raises several unrelated types for a bad file
        raise SheetError(f"could not open {path.name} as a workbook: {error}") from error
    try:
        worksheet = _pick_sheet(workbook, sheet)
        formulas = _formula_values(path, worksheet.title)
        grid = _grid(worksheet)
        header_index = (header_row - 1) if header_row else _find_header_row(grid, max_scan_rows)
        if header_index >= len(grid):
            raise SheetError(f"{worksheet.title} has no row {header_index + 1}")
        report = SheetReport(sheet=worksheet.title, header_row=header_index + 1)
        columns = _header_names(grid[header_index], report)
        report.columns = columns
        records: list[dict[str, Any]] = []
        for offset, row in enumerate(grid[header_index + 1 :], start=header_index + 2):
            report.rows_read += 1
            cleaned: dict[str, Any] = {}
            for index, column in enumerate(columns):
                raw = row[index] if index < len(row) else None
                formula = formulas.get((offset, index + 1))
                cleaned[column] = _clean_cell(raw, column, offset, report, formula)
            if all(value in _EMPTY for value in cleaned.values()):
                report.skipped.append(SkippedRow(offset, "blank row"))
                continue
            records.append(cleaned)
        report.records = len(records)
        return SheetResult(sheet=worksheet.title, records=records, report=report)
    finally:
        workbook.close()


def read_workbook(path: str | Path, *, header_row: Optional[int] = None) -> list[SheetResult]:
    """Every sheet that has more than a header row, in workbook order."""
    openpyxl = _openpyxl()
    workbook = openpyxl.load_workbook(filename=str(path), data_only=True)
    try:
        names = list(workbook.sheetnames)
    finally:
        workbook.close()
    results = []
    for name in names:
        result = read_sheet(path, sheet=name, header_row=header_row)
        if result.records:
            results.append(result)
    return results


def to_records(path: str | Path, **kwargs: Any) -> list[dict[str, Any]]:
    """Just the records, when you do not want the report."""
    return read_sheet(path, **kwargs).records


def _openpyxl() -> Any:
    try:
        import openpyxl  # noqa: PLC0415 - optional dependency, imported where it is used
    except ImportError as error:
        raise SheetError(
            "reading Excel files needs openpyxl: pip install 'plainkit[excel]'"
        ) from error
    return openpyxl


def _pick_sheet(workbook: Any, sheet: Optional[str | int]) -> Any:
    if sheet is None:
        return workbook.worksheets[0]
    if isinstance(sheet, int):
        if sheet >= len(workbook.worksheets):
            raise SheetError(f"workbook has {len(workbook.worksheets)} sheets, asked for index {sheet}")
        return workbook.worksheets[sheet]
    if sheet not in workbook.sheetnames:
        raise SheetError(f"no sheet {sheet!r}; the workbook has {workbook.sheetnames}")
    return workbook[sheet]


def _formula_values(path: Path, sheet_name: str) -> dict[tuple[int, int], str]:
    """Cells that hold a formula, so a formula with no cached value can be reported."""
    openpyxl = _openpyxl()
    workbook = openpyxl.load_workbook(filename=str(path), data_only=False)
    try:
        worksheet = workbook[sheet_name]
        found: dict[tuple[int, int], str] = {}
        for row in worksheet.iter_rows():
            for cell in row:
                if isinstance(cell.value, str) and cell.value.startswith("="):
                    found[(cell.row, cell.column)] = cell.value
        return found
    finally:
        workbook.close()


def _grid(worksheet: Any) -> list[list[Any]]:
    """Every cell value with merged ranges filled, so a merged header reads on each column."""
    merged: dict[tuple[int, int], Any] = {}
    for cell_range in worksheet.merged_cells.ranges:
        top_left = worksheet.cell(row=cell_range.min_row, column=cell_range.min_col).value
        for row in range(cell_range.min_row, cell_range.max_row + 1):
            for column in range(cell_range.min_col, cell_range.max_col + 1):
                if (row, column) != (cell_range.min_row, cell_range.min_col):
                    merged[(row, column)] = top_left
    grid: list[list[Any]] = []
    for row in worksheet.iter_rows():
        grid.append([merged.get((cell.row, cell.column), cell.value) for cell in row])
    while grid and all(value in _EMPTY for value in grid[-1]):
        grid.pop()
    return grid


def _find_header_row(grid: Sequence[Sequence[Any]], max_scan_rows: int) -> int:
    """The row within the scan window that looks most like a header.

    A merged title row copies one value across every column and a data row can hold
    as many different values as the header, so what marks a header is its shape:
    different short text labels with no digits in them, with a row of data underneath.
    """
    best_index = 0
    best_score = -1.0
    for index, row in enumerate(grid[:max_scan_rows]):
        if index + 1 >= len(grid):
            continue
        filled = [value for value in row if value not in _EMPTY]
        if len(filled) < 2:
            continue
        labels = {
            str(value).strip().lower()
            for value in filled
            if isinstance(value, str) and len(value) <= 40 and not any(character.isdigit() for character in value)
        }
        score = len(labels) + 0.1 * len(filled)
        if score > best_score:
            best_index, best_score = index, score
    return best_index


def _header_names(row: Sequence[Any], report: SheetReport) -> list[str]:
    names: list[str] = []
    seen: dict[str, int] = {}
    for index, value in enumerate(row):
        text = _text(value)
        if not text:
            text = f"column_{index + 1}"
            report.fixes.append(
                Fix(report.header_row, text, "empty-header", "column had no name; named it after its position")
            )
        if text in seen:
            seen[text] += 1
            renamed = f"{text}_{seen[text]}"
            report.fixes.append(
                Fix(report.header_row, renamed, "duplicate-header", f"a second column was also called {text!r}")
            )
            text = renamed
        else:
            seen[text] = 1
        names.append(text)
    return names


def _text(value: Any) -> str:
    if value is None:
        return ""
    text = unicodedata.normalize("NFKC", str(value))
    text = text.replace("\u00a0", " ").replace("\u200b", "").replace("\ufeff", "")
    return " ".join(text.split())


def _looks_like_phone(column: str) -> bool:
    lowered = column.lower()
    return any(hint in lowered for hint in PHONE_HINTS)


def _clean_cell(
    value: Any,
    column: str,
    row_number: int,
    report: SheetReport,
    formula: Optional[str] = None,
) -> Any:
    if value is None:
        if formula:
            report.fixes.append(
                Fix(row_number, column, "formula-without-value",
                    f"cell holds {formula!r} but the file saved no result; open and re-save it in Excel")
            )
        return None
    if isinstance(value, bool):
        return value
    if isinstance(value, (_datetime.datetime, _datetime.date, _datetime.time)):
        report.fixes.append(
            Fix(row_number, column, "date-to-text", f"{value} written as ISO text so it survives JSON")
        )
        return value.isoformat()
    if isinstance(value, (int, float)):
        if _looks_like_phone(column):
            report.fixes.append(
                Fix(row_number, column, "phone-as-number", f"{value!r} kept as text so digits are not lost")
            )
            return str(int(value)) if float(value).is_integer() else str(value)
        if isinstance(value, float) and value.is_integer():
            return int(value)
        return value
    if isinstance(value, str):
        cleaned = _text(value)
        if cleaned != value:
            report.fixes.append(
                Fix(row_number, column, "whitespace", f"{value!r} trimmed to {cleaned!r}")
            )
        folded = to_ascii_digits(cleaned)
        if folded != cleaned:
            report.fixes.append(
                Fix(row_number, column, "arabic-digits", f"{cleaned!r} folded to {folded!r}")
            )
        return folded
    return value
