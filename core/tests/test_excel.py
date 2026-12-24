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
    unique = {("mark",): "Shelf Mark {mark} is also in"}
    code_columns = ("Shelf Mark",)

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


def test_a_code_may_repeat_when_only_the_combination_has_to_be_unique():
    class CopyImport(BookImport):
        unique = {("mark", "title"): "{title} with the mark {mark} is also in"}

    rows = [["Shelf Mark", "Title"], ["A1", "Atlas"], ["A1", "Poems"], ["a1", "Atlas"], ["A2", "Atlas"], ["A3", None], ["A3", None]]
    result = check_file(workbook(*rows), CopyImport())
    assert [row.number for row in result.good] == [3, 5]
    assert reasons(result) == {
        2: ["Atlas with the mark A1 is also in row 4."],
        4: ["Atlas with the mark A1 is also in row 2."],
        6: ["Title is empty."],
        7: ["Title is empty."],
    }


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


def number_cells(*cells):
    """Each cell is a value and the number format that Excel shows it with."""
    file = workbook(["Shelf Mark", "Title"], *([value, "Atlas"] for value, _ in cells))
    book = openpyxl.load_workbook(file)
    for row, (_, number_format) in enumerate(cells, start=2):
        book.active.cell(row, 1).number_format = number_format
    file = io.BytesIO()
    book.save(file)
    return file


@pytest.mark.parametrize(
    ("value", "number_format", "shown"),
    [(46, "0000", "0046"), (46.0, "00000", "00046"), (0, "00", "00"), (46, "[$-4009]0000;-0000", "0046"),
     (460012, "000-0000", "0460012"), (46, '"CS"0000', "0046")],
)
def test_a_code_stored_as_a_number_that_shows_zeros_is_refused(value, number_format, shown):
    result = check_file(number_cells((value, number_format)), BookImport())
    assert reasons(result) == {2: [
        f"Shelf Mark shows zeros in front, but Excel stored the number {int(value)}. "
        "Format the column as Text, then type it again."
    ]}
    assert result.bad[0].values["Shelf Mark"] == shown  # so the rows to fix don't lose the zeros either


def test_other_number_formats_are_read_as_before():
    result = check_file(
        number_cells((46, "General"), (47, "0"), (4812, "0000"), (48, "0.00"), (1234, "#,##0"), ("0049", "@"), ("0050", "0000")),
        BookImport(),
    )
    assert not result.bad
    assert [row.data["mark"] for row in result.good] == ["46", "47", "4812", "48", "1234", "0049", "0050"]


def test_zeros_only_matter_in_code_columns_and_the_right_row_is_refused():
    file = workbook(["Notes", "Title", "Shelf Mark"], [None, 3, "A1"], [], [None, 4, 46])
    book = openpyxl.load_workbook(file)
    book.active["B2"].number_format = book.active["C4"].number_format = "0000"
    file = io.BytesIO()
    book.save(file)
    result = check_file(file, BookImport())
    assert [row.data for row in result.good] == [{"mark": "A1", "title": "3"}]
    assert list(reasons(result)) == [4]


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


def test_a_sheet_that_is_too_wide_is_refused_before_it_is_read(monkeypatch):
    """Colouring a whole row in Excel stores all 16,384 columns, and reading those took 13 seconds."""
    book = openpyxl.Workbook()
    book.active.append(["Shelf Mark", "Title"])
    book.active.append(["1", "Stacks"])
    book.active.cell(2, 16384).fill = openpyxl.styles.PatternFill("solid", fgColor="FFFF00")
    file = io.BytesIO()
    book.save(file)
    monkeypatch.setattr(excel.pd, "read_excel", lambda *args, **kwargs: pytest.fail("It was read anyway."))
    with pytest.raises(ImportFileError, match="more than 100 columns"):
        check_file(file, BookImport())


def test_a_hundred_columns_are_fine():
    row = [f"Extra {number}" for number in range(98)]
    result = check_file(workbook(["Shelf Mark", "Title", *row], ["1", "Stacks", *row]), BookImport())
    assert len(result.good) == 1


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
