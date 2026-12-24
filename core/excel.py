"""One Excel import for students, attendance and results. Each of them only describes its own columns."""
import datetime
import io
import re
import zipfile
from collections import defaultdict
from dataclasses import dataclass, field
from typing import Any, BinaryIO

import openpyxl
import pandas as pd
from django.conf import settings
from openpyxl.cell.cell import ILLEGAL_CHARACTERS_RE
from openpyxl.styles import Alignment, Font
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.properties import PageSetupProperties

from accounts.models import User

MAX_ROWS = 2000
MAX_COLUMNS = 100
MAX_UNPACKED_BYTES = 50 * 1024 * 1024
FORMULA_STARTS = ("=", "+", "-", "@")


class ImportFileError(Exception):
    """The whole file can't be used. The message tells the Admin what to fix."""


@dataclass
class ImportRow:
    number: int  # as Excel numbers it, with the headings in row 1
    values: dict[str, str]
    data: dict[str, Any] = field(default_factory=dict)
    reasons: list[str] = field(default_factory=list)


@dataclass
class ImportResult:
    good: list[ImportRow]
    bad: list[ImportRow]


class ExcelImport:
    """Describe one kind of file by filling in these attributes and methods."""

    name: str
    row_name: str  # one row, as in "Add 12 students"
    columns: tuple[str, ...]
    name_columns: tuple[str, ...]  # enough to recognise a row in the list of mistakes
    # Keys in the clean data that may appear only once together, and the message up to the other row's number.
    unique: dict[tuple[str, ...], str]
    code_columns: tuple[str, ...]  # where 0046 and 46 are not the same

    def prepare(self, rows: list[ImportRow]) -> None:
        """Load what check_row needs in a few queries, so there isn't one query per row."""

    def check_row(self, values: dict[str, str]) -> tuple[dict[str, Any], list[str]]:
        """Return the clean data and the reasons against it. An empty cell already has its reason."""
        raise NotImplementedError

    def save(self, rows: list[ImportRow], by: User) -> Any:
        raise NotImplementedError


def check_file(file: BinaryIO, definition: ExcelImport) -> ImportResult:
    rows = read_rows(file, definition.columns)
    lost_zeros = restore_zeros(file, rows, definition)
    definition.prepare(rows)
    for row in rows:
        row.reasons = [f"{column} is empty." for column in definition.columns if not row.values[column]]
        row.data, reasons = definition.check_row(row.values)
        row.reasons += [*lost_zeros.get(row.number, []), *reasons]
    refuse_duplicates(rows, definition.unique)
    return ImportResult([row for row in rows if not row.reasons], [row for row in rows if row.reasons])


def read_rows(file: BinaryIO, columns: tuple[str, ...]) -> list[ImportRow]:
    table = read_table(file)
    if not table:
        raise ImportFileError("This file is empty. Start from the template.")
    positions = find_columns(table[0], columns)
    if len(table) - 1 > MAX_ROWS:
        raise ImportFileError(f"This file has more than {MAX_ROWS:,} rows. Split it into smaller files.")
    rows = [
        ImportRow(number, {column: cells[position] for column, position in positions.items()})
        for number, cells in enumerate(table[1:], start=2)
        if any(cells)
    ]
    if not rows:
        raise ImportFileError("This file has headings but no rows under them.")
    return rows


def read_table(file: BinaryIO) -> list[list[str]]:
    try:
        with zipfile.ZipFile(file) as archive:
            if sum(part.file_size for part in archive.infolist()) > MAX_UNPACKED_BYTES:
                raise ImportFileError("This file can't be opened because it is too large when unpacked.")
        file.seek(0)
        refuse_wide_sheet(file)
        file.seek(0)
        # One row past the limit is enough to see that there are too many.
        sheet = pd.read_excel(
            file, dtype=str, engine="openpyxl", keep_default_na=False, header=None, nrows=MAX_ROWS + 2
        )
    except ImportFileError:
        raise
    except Exception as error:  # a damaged file can fail in any part of the zip, XML or Excel readers
        raise ImportFileError("This file can't be opened. Save it in Excel as .xlsx and upload it again.") from error
    # Excel's own error cells, such as #N/A, arrive as a number instead of text.
    return [[cell.strip() if isinstance(cell, str) else "" for cell in row] for row in sheet.itertuples(index=False)]


def refuse_wide_sheet(file: BinaryIO) -> None:
    """Excel stores all 16,384 columns of a row that is coloured as a whole, and pandas needs many seconds for them."""
    sheet = first_sheet(file)
    if any(len(row) > MAX_COLUMNS for row in sheet.iter_rows(max_row=MAX_ROWS + 2)):
        raise ImportFileError(f"This file uses more than {MAX_COLUMNS} columns. Copy the rows into the template.")


def first_sheet(file: BinaryIO):
    sheet = openpyxl.load_workbook(file, read_only=True, data_only=True).worksheets[0]
    sheet.reset_dimensions()  # some programs write the wrong size, and pandas ignores it too
    return sheet


def restore_zeros(file: BinaryIO, rows: list[ImportRow], definition: ExcelImport) -> dict[int, list[str]]:
    """Finds codes that Excel shows as 0046 but stores as 46. Only the cell's number format gives them away.

    The row is refused, because the file doesn't say which of the two is right. It gets the zeros back
    as well, so the list of rows to fix shows what the Admin sees in Excel.
    """
    sheet = first_sheet(file)
    cells = list(sheet.iter_rows(max_row=rows[-1].number))
    positions = find_columns([str(cell.value or "") for cell in cells[0]], definition.code_columns)
    problems = {}
    for row in rows:
        for column, position in positions.items():
            cell = cells[row.number - 1][position] if position < len(cells[row.number - 1]) else None
            if cell is None or type(cell.value) not in (int, float) or not float(cell.value).is_integer():
                continue
            number = int(cell.value)
            shown = str(number).zfill(shown_digits(cell.number_format))
            if shown != str(number):
                row.values[column] = shown
                problems.setdefault(row.number, []).append(
                    f"{column} shows zeros in front, but Excel stored the number {number}. "
                    "Format the column as Text, then type it again."
                )
    return problems


def shown_digits(number_format: str) -> int:
    """How many digits a format always shows before the decimal point: 4 for 0000."""
    positive = re.sub(r'"[^"]*"|\\.|\[[^\]]*\]', "", number_format).split(";")[0]
    return re.split(r"[.Ee]", positive)[0].count("0")


def find_columns(headings: list[str], columns: tuple[str, ...]) -> dict[str, int]:
    found = [" ".join(heading.split()).casefold() for heading in headings]
    missing = [column for column in columns if column.casefold() not in found]
    if missing:
        start = "This column is missing" if len(missing) == 1 else "These columns are missing"
        raise ImportFileError(f"{start}: {', '.join(missing)}. Check the headings in row 1, or start from the template.")
    for column in columns:
        if found.count(column.casefold()) > 1:
            raise ImportFileError(f"The column {column} appears twice. Keep only one.")
    return {column: found.index(column.casefold()) for column in columns}


def refuse_duplicates(rows: list[ImportRow], unique: dict[tuple[str, ...], str]) -> None:
    """Refuses every copy, because the file doesn't say which one is right."""
    for keys, message in unique.items():
        copies = defaultdict(list)
        for row in rows:
            if all(row.data.get(key) for key in keys):
                copies[tuple(row.data[key] for key in keys)].append(row)
        for same in copies.values():
            for row in same if len(same) > 1 else []:
                others = [other.number for other in same if other is not row]
                row.reasons.append(f"{message.format(**row.data)} {describe_rows(others)}.")


def describe_rows(numbers: list[int]) -> str:
    if len(numbers) == 1:
        return f"row {numbers[0]}"
    if len(numbers) > 3:
        return f"rows {numbers[0]}, {numbers[1]} and {len(numbers) - 2} more"
    return f"rows {', '.join(map(str, numbers[:-1]))} and {numbers[-1]}"


def build_workbook(columns: tuple[str, ...], rows: list[list[Any]]) -> bytes:
    """Every cell is text, so 0012 keeps its zeros and nothing a person typed can run as a formula."""
    book = openpyxl.Workbook()
    sheet = book.active
    sheet.append(columns)
    for row in rows:
        sheet.append([as_safe_text(value) for value in row])
    for cell in sheet[1]:
        cell.font = Font(bold=True)
    for position, column in enumerate(columns, start=1):
        dimension = sheet.column_dimensions[get_column_letter(position)]
        dimension.number_format = "@"
        longest = max([len(column), *(len(str(row[position - 1])) for row in rows)])
        dimension.width = min(longest + 4, 60)
    for row in sheet.iter_rows():
        for cell in row:
            cell.number_format = "@"
    sheet.freeze_panes = "A2"
    file = io.BytesIO()
    book.save(file)
    return file.getvalue()


def as_safe_text(value: Any) -> str:
    text = str(value)
    return f"'{text}" if text.startswith(FORMULA_STARTS) else text


# ---------- Reports ----------

# Indian grouping: ₹1,25,000.00. Excel itself only groups by three.
RUPEES = '[>=10000000]"₹"##\\,##\\,##\\,##0.00;[>=100000]"₹"##\\,##\\,##0.00;"₹"##,##0.00'
NUMBER_FORMATS = {"money": RUPEES, "percent": '0.0"%"', "whole": "0", "marks": "General", "date": "dd mmm yyyy"}


def build_report_workbook(report, filters: str, made_on: datetime.date) -> bytes:
    """Numbers and dates are real ones, so they can be added up and sorted. Everything else is text."""
    book = openpyxl.Workbook()
    sheet = book.active
    sheet.title = report.title.removesuffix(" report")
    head = [
        (settings.BRAND_NAME, report.title, "text"), ("Filters", filters, "text"), ("Counted", report.note, "text"),
        ("Made on", made_on, "date"), *((figure.label, figure.value, figure.kind) for figure in report.figures),
    ]
    for number, (label, value, kind) in enumerate(head, start=1):
        put(sheet, number, 1, label, "text")
        put(sheet, number, 2, value, kind)
    for cell in sheet["B"]:
        cell.alignment = Alignment(horizontal="left")

    top = len(head) + 2
    lines = [[column.title for column in report.columns], *report.rows, *([report.totals] if report.totals else [])]
    for number, line in enumerate(lines):
        for position, (column, value) in enumerate(zip(report.columns, line), start=1):
            cell = put(sheet, top + number, position, value, "text" if number == 0 else column.kind)
            if number == 0:
                cell.alignment = Alignment(horizontal="right" if column.is_number else "left")
    for number in (1, top, *([sheet.max_row] if report.totals else [])):
        for cell in sheet[number]:
            cell.font = Font(bold=True)

    for position, column in enumerate(report.columns, start=1):
        longest = max(len(str(line[position - 1])) for line in lines)
        extra = 6 if column.kind == "money" else 3  # room for the ₹ sign and the commas
        sheet.column_dimensions[get_column_letter(position)].width = min(max(longest + extra, 12), 45)
    last = get_column_letter(len(report.columns))
    sheet.freeze_panes = f"A{top + 1}"
    sheet.auto_filter.ref = f"A{top}:{last}{top + len(report.rows)}"  # without the totals, or sorting would move them
    sheet.print_title_rows = f"{top}:{top}"
    sheet.page_setup.orientation, sheet.page_setup.fitToHeight = "landscape", 0
    sheet.sheet_properties.pageSetUpPr = PageSetupProperties(fitToPage=True)
    file = io.BytesIO()
    book.save(file)
    return file.getvalue()


def put(sheet, row: int, position: int, value: Any, kind: str):
    cell = sheet.cell(row, position)
    if kind in NUMBER_FORMATS:
        cell.value, cell.number_format = value, NUMBER_FORMATS[kind]
    elif value not in (None, ""):
        cell.value, cell.number_format = ILLEGAL_CHARACTERS_RE.sub("", as_safe_text(value)), "@"
    return cell
