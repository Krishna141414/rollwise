"""The shared import engine, tested with a small made-up import. Each real one has its own tests."""
import io
import zipfile

import openpyxl
import pytest

from core import excel
from core.excel import ExcelImport, ImportFileError, build_workbook, check_file


class BookImport(ExcelImport):
    name = "Books"
    columns = ("Shelf Mark", "Title")
    unique_fields = {"mark": "Shelf Mark"}

    def check_row(self, values):
        data = {"mark": values["Shelf Mark"].upper(), "title": values["Title"]}
        return data, ["Title is too long."] if len(values["Title"]) > 10 else []


def workbook(*rows):
    book = openpyxl.Workbook()
    for row in rows:
        book.active.append(row)
    file = io.BytesIO()
    book.save(file)
    file.seek(0)
    return file


def reasons(result):
    return {row.number: row.reasons for row in result.bad}


def test_reads_text_and_ignores_header_case_and_spaces():
    result = check_file(workbook([" shelf  MARK ", "title", "Notes"], ["0012", " Atlas ", "x"], [12, 3.0, None]), BookImport())
    assert not result.bad
    assert [row.data for row in result.good] == [{"mark": "0012", "title": "Atlas"}, {"mark": "12", "title": "3"}]


def test_empty_rows_are_skipped_and_row_numbers_match_excel():
    result = check_file(workbook(["Shelf Mark", "Title"], ["A1", "Atlas"], [], [" ", ""], ["A2", "Far too long a title"]), BookImport())
    assert [row.number for row in result.good] == [2]
    assert reasons(result) == {5: ["Title is too long."]}


def test_missing_columns_are_named():
    with pytest.raises(ImportFileError, match="These columns are missing: Shelf Mark, Title"):
        check_file(workbook(["Colour"], ["red"]), BookImport())
    with pytest.raises(ImportFileError, match="This column is missing: Title"):
        check_file(workbook(["Shelf Mark"], ["A1"]), BookImport())


def test_a_column_that_appears_twice_stops_the_file():
    with pytest.raises(ImportFileError, match="Title appears twice"):
        check_file(workbook(["Shelf Mark", "Title", "TITLE"], ["A1", "x", "y"]), BookImport())


def test_empty_required_cell_has_its_own_message():
    book = workbook(["Shelf Mark", "Title"], ["A1", None])
    assert reasons(check_file(book, BookImport())) == {2: ["Title is empty."]}


def test_an_excel_error_cell_counts_as_empty():
    book = openpyxl.Workbook()
    book.active.append(["Shelf Mark", "Title"])
    book.active.append(["A1", "#N/A"])
    book.active["B2"].data_type = "e"
    file = io.BytesIO()
    book.save(file)
    assert reasons(check_file(file, BookImport())) == {2: ["Title is empty."]}


def test_every_copy_of_a_duplicate_is_refused():
    result = check_file(workbook(["Shelf Mark", "Title"], ["a1", "x"], ["B1", "y"], ["A1", "z"], ["A1", "w"]), BookImport())
    assert [row.number for row in result.good] == [3]
    assert reasons(result) == {
        2: ["Shelf Mark A1 is also in rows 4 and 5."],
        4: ["Shelf Mark A1 is also in rows 2 and 5."],
        5: ["Shelf Mark A1 is also in rows 2 and 4."],
    }


def test_no_rows_and_too_many_rows(monkeypatch):
    with pytest.raises(ImportFileError, match="no rows"):
        check_file(workbook(["Shelf Mark", "Title"]), BookImport())
    with pytest.raises(ImportFileError, match="empty"):
        check_file(workbook(), BookImport())
    monkeypatch.setattr(excel, "MAX_ROWS", 2)
    check_file(workbook(["Shelf Mark", "Title"], ["1", "a"], ["2", "b"]), BookImport())
    with pytest.raises(ImportFileError, match="more than 2 rows"):
        check_file(workbook(["Shelf Mark", "Title"], ["1", "a"], ["2", "b"], ["3", "c"]), BookImport())


def test_a_file_that_is_not_a_workbook():
    for content in (b"Roll Number,Name\n1,Asha", b"", b"PK\x03\x04 broken"):
        with pytest.raises(ImportFileError, match="can't be opened"):
            check_file(io.BytesIO(content), BookImport())
    other_zip = io.BytesIO()
    with zipfile.ZipFile(other_zip, "w") as archive:
        archive.writestr("readme.txt", "hello")
    with pytest.raises(ImportFileError, match="can't be opened"):
        check_file(other_zip, BookImport())


def test_a_small_file_that_unpacks_to_a_huge_one_is_refused():
    bomb = io.BytesIO()
    with zipfile.ZipFile(bomb, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("xl/worksheets/sheet1.xml", b"0" * (excel.MAX_UNPACKED_BYTES + 1))
    assert len(bomb.getvalue()) < 2 * 1024 * 1024
    with pytest.raises(ImportFileError, match="can't be opened"):
        check_file(bomb, BookImport())


def test_written_files_keep_text_and_cannot_run_formulas():
    content = build_workbook(("Roll Number", "Name"), [["0012", "=1+1"], ["-5", "@sum"], ["A1", "+91 98"]])
    sheet = openpyxl.load_workbook(io.BytesIO(content)).active
    rows = [[cell.value for cell in row] for row in sheet]
    assert rows == [["Roll Number", "Name"], ["0012", "'=1+1"], ["'-5", "'@sum"], ["A1", "'+91 98"]]
    assert all(cell.data_type == "s" for row in sheet for cell in row)


def test_an_empty_template_formats_its_columns_as_text():
    sheet = openpyxl.load_workbook(io.BytesIO(build_workbook(("Roll Number", "Name"), []))).active
    assert sheet.max_row == 1
    assert {sheet.column_dimensions[letter].number_format for letter in "AB"} == {"@"}
