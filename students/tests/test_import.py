"""Student import, always with real .xlsx files sent through the page."""
import io
import re
from base64 import b64decode

import openpyxl
import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from django.urls import reverse

from academics.models import Course, Department
from accounts.models import User
from core import import_views
from core.models import AuditLog
from students.models import Student

pytestmark = pytest.mark.django_db

HEADINGS = ["Roll Number", "Name", "Email", "Department", "Course", "Semester", "Section"]
GOOD = ["CS25001", "Ravi Rao", "ravi@example.com", "Computer Science", "B.Tech CSE", 3, "a"]


@pytest.fixture
def office(client, admin, course, settings, tmp_path):
    settings.PRIVATE_DIR = tmp_path
    client.force_login(admin)
    return client


def xlsx(*rows, headings=HEADINGS, name="students.xlsx"):
    book = openpyxl.Workbook()
    book.active.append(headings)
    for row in rows:
        book.active.append(row)
        if isinstance(row[0], str):
            book.active.cell(book.active.max_row, 1).number_format = "@"
    file = io.BytesIO()
    book.save(file)
    return SimpleUploadedFile(name, file.getvalue())


def change(**values):
    return [values.get(heading.split()[0].lower(), cell) for heading, cell in zip(HEADINGS, GOOD)]


def upload(client, file, **fields):
    data = {"action": "check", "file": file, "academic_year": "2026-27", "admission_year": "2025"} | fields
    return client.post(reverse("student_import"), data, follow=True)


def confirm(client):
    return client.post(reverse("student_import"), {"action": "import"})


def reasons(response):
    return {row.number: row.reasons for row in response.context["result"].bad}


def saved_files(tmp_path):
    return list((tmp_path / "uploads").glob("*"))


def test_a_good_file_imports(office, tmp_path):
    second = ["0012", "Meera Nair", "Meera@Example.com", "computer science", "b.tech cse", "3", "B"]
    response = upload(office, xlsx(GOOD, second))
    assert reasons(response) == {} and "2 rows are ready" in response.content.decode()
    assert not Student.objects.exists() and len(saved_files(tmp_path)) == 1

    response = confirm(office)

    assert Student.objects.count() == 2 and saved_files(tmp_path) == []
    student = Student.objects.select_related("user").get(roll_number="0012")
    assert (student.user.username, student.user.email, student.section) == ("0012", "meera@example.com", "B")
    assert (student.academic_year, student.admission_year, student.semester) == ("2026-27", 2025, 3)
    assert student.user.must_change_password
    row = AuditLog.objects.get()
    assert row.action == "Excel imported"
    assert row.new_value == {"file": "students.xlsx", "added": 2, "left_out": 0}
    assert "no-store" in response["Cache-Control"]


def test_the_passwords_can_be_downloaded_once(office):
    upload(office, xlsx(GOOD))
    html = confirm(office).content.decode()
    encoded = re.search(r'href="data:[^;]+;base64,([^"]+)"', html).group(1)
    rows = [list(row) for row in openpyxl.load_workbook(io.BytesIO(b64decode(encoded))).active.values]
    assert rows[0] == ["Roll Number", "Name", "Temporary Password"]
    assert rows[1][:2] == ["CS25001", "Ravi Rao"]
    assert User.objects.get(username="CS25001").check_password(rows[1][2])
    assert rows[1][2] not in office.get(reverse("student_import")).content.decode()


def test_each_bad_row_shows_its_reason_and_is_not_saved(office, student):
    response = upload(office, xlsx(
        GOOD,
        change(roll="CS25002", email="same@example.com"),
        change(roll="cs25002", email="other@example.com"),
        change(roll="CS25003", email="c@example.com", course="B.Tech Civil"),
        change(roll="CS25004", email="d@example.com", department="Fine Arts"),
        change(roll="CS25005", email="not-an-email"),
        change(roll="CS25006", email="f@example.com", name=None),
        change(roll="0012", email="g@example.com"),
        change(roll="CS25008", email="ASHA@example.com"),
        change(roll="CS25009", email="i@example.com", semester=9),
        change(roll="CS25010", email="j@example.com", semester="three"),
        change(roll="CS25011", email="Ravi@example.com"),
    ))
    assert reasons(response) == {
        2: ["Email ravi@example.com is also in row 13."],
        3: ["Roll Number CS25002 is also in row 4."],
        4: ["Roll Number CS25002 is also in row 3."],
        5: ["Course B.Tech Civil was not found in Computer Science."],
        6: ["Department Fine Arts was not found."],
        7: ["Email: Enter a full email address, such as name@example.com."],
        8: ["Name is empty."],
        9: ["Roll number 0012 is already used."],
        10: ["asha@example.com is already used."],
        11: ["B.Tech CSE has only 8 semesters."],
        12: ["Semester: Enter a whole number."],
        13: ["Email ravi@example.com is also in row 2."],
    }
    html = response.content.decode()
    assert "Course B.Tech Civil was not found in Computer Science." in html
    assert 'value="import"' not in html  # nothing good is left, so there is nothing to confirm


def test_good_rows_are_saved_and_bad_ones_are_left_out(office):
    upload(office, xlsx(GOOD, change(roll="CS25002", email="bad")))
    response = confirm(office)
    assert list(Student.objects.values_list("roll_number", flat=True)) == ["CS25001"]
    assert AuditLog.objects.get().new_value == {"file": "students.xlsx", "added": 1, "left_out": 1}
    assert "1 student added" in response.content.decode()


def test_bad_rows_can_be_downloaded_fixed_and_uploaded_again(office):
    html = upload(office, xlsx(change(email="bad"), change(roll="0012", email=None))).content.decode()
    encoded = re.search(r'href="data:[^;]+;base64,([^"]+)"', html).group(1)
    rows = [list(row) for row in openpyxl.load_workbook(io.BytesIO(b64decode(encoded))).active.values]
    assert rows[0] == [*HEADINGS, "Excel Row", "Reason"]
    assert rows[1][-2:] == ["2", "Email: Enter a full email address, such as name@example.com."]
    assert rows[2][0] == "0012"
    rows[1][2], rows[2][2] = "a@example.com", "b@example.com"
    assert reasons(upload(office, xlsx(*rows[1:], headings=rows[0]))) == {}


def test_a_roll_number_stored_as_a_number_is_never_saved_without_its_zeros(office):
    book = openpyxl.load_workbook(xlsx(GOOD, change(roll=46, email="b@example.com")))
    book.active["A3"].number_format = "0000"
    file = io.BytesIO()
    book.save(file)

    response = upload(office, SimpleUploadedFile("students.xlsx", file.getvalue()))
    assert list(reasons(response)) == [3]
    html = response.content.decode()
    assert "Format the column as Text, then type it again." in html

    confirm(office)
    assert list(Student.objects.values_list("roll_number", flat=True)) == ["CS25001"]


def test_a_missing_column_stops_the_file(office, tmp_path):
    response = upload(office, xlsx(GOOD[:2] + GOOD[3:], headings=[h for h in HEADINGS if h != "Email"]))
    assert "This column is missing: Email." in response.content.decode()
    assert saved_files(tmp_path) == []


def test_only_small_xlsx_files_are_accepted(office, tmp_path):
    for file, message in [
        (xlsx(GOOD, name="students.xls"), "Choose an Excel file that ends in .xlsx."),
        (SimpleUploadedFile("students.xlsx", b"Roll Number,Name"), "can&#x27;t be opened"),
        (SimpleUploadedFile("students.xlsx", b"0" * (2 * 1024 * 1024 + 1)), "larger than 2 MB"),
        (SimpleUploadedFile("students.xlsx", b""), "This file is empty."),
        ("", "Choose an Excel file."),
    ]:
        assert message in upload(office, file).content.decode()
    assert saved_files(tmp_path) == []


def test_years_are_required_for_the_whole_file(office):
    html = upload(office, xlsx(GOOD), academic_year="", admission_year="").content.decode()
    assert "Enter the academic year." in html and "Enter the admission year." in html


def test_confirm_checks_again(office, course):
    upload(office, xlsx(GOOD, change(roll="CS25002", email="b@example.com")))
    User.objects.create_user("CS25002", "someone@example.com", "x", name="Taken Meanwhile")
    confirm(office)
    assert list(Student.objects.values_list("roll_number", flat=True)) == ["CS25001"]


def test_confirm_with_nothing_left_saves_nothing_and_says_so(office):
    upload(office, xlsx(GOOD))
    Course.objects.update(status="Inactive")
    response = confirm(office)
    assert not Student.objects.exists() and not AuditLog.objects.exists()
    assert "Course B.Tech CSE is inactive." in office.get(response.url).content.decode()


def test_confirming_twice_adds_nothing(office):
    upload(office, xlsx(GOOD))
    confirm(office)
    assert confirm(office).url == reverse("student_import")
    assert Student.objects.count() == 1 and AuditLog.objects.count() == 1


def test_an_error_while_saving_leaves_nothing_behind(office, monkeypatch):
    upload(office, xlsx(GOOD, change(roll="CS25002", email="b@example.com")))
    from students import excel_import

    real, calls = excel_import.create_student, []

    def fail_on_second(**fields):
        calls.append(fields)
        if len(calls) == 2:
            raise RuntimeError("disk full")
        return real(**fields)

    monkeypatch.setattr(excel_import, "create_student", fail_on_second)
    with pytest.raises(RuntimeError):
        confirm(office)
    assert not Student.objects.exists() and not User.objects.filter(user_type="Student").exists()


def test_cancel_and_a_second_upload_delete_the_first_file(office, tmp_path):
    upload(office, xlsx(GOOD))
    upload(office, xlsx(change(roll="CS25002")))
    assert len(saved_files(tmp_path)) == 1
    office.post(reverse("student_import"), {"action": "cancel"})
    assert saved_files(tmp_path) == [] and not Student.objects.exists()


def test_files_left_behind_for_a_day_are_removed(office, tmp_path, monkeypatch):
    upload(office, xlsx(GOOD))
    office.logout()
    monkeypatch.setattr(import_views, "KEEP_SECONDS", -1)
    office.force_login(User.objects.get(username="office"))
    upload(office, xlsx(change(roll="CS25002")))
    assert len(saved_files(tmp_path)) == 1


def test_same_course_name_in_two_departments(office):
    commerce = Department.objects.create(department_name="Commerce")
    Course.objects.create(department=commerce, course_name="B.Tech CSE", duration=3, total_semesters=2)
    response = upload(office, xlsx(change(department="Commerce")))
    assert reasons(response) == {2: ["B.Tech CSE has only 2 semesters."]}


def test_checking_does_not_run_a_query_per_row(office, django_assert_max_num_queries):
    rows = [change(roll=f"CS25{number:03}", email=f"s{number}@example.com") for number in range(100)]
    upload(office, xlsx(*rows))
    with django_assert_max_num_queries(12):
        assert "100 rows are ready" in office.get(reverse("student_import")).content.decode()


def test_the_template_has_exactly_the_required_columns(office):
    response = office.get(reverse("student_template"))
    assert 'filename="students-template.xlsx"' in response["Content-Disposition"]
    sheet = openpyxl.load_workbook(io.BytesIO(response.content)).active
    assert [cell.value for cell in sheet[1]] == HEADINGS
    assert sheet.column_dimensions["A"].number_format == "@"


def test_names_in_other_scripts_are_refused_and_accents_are_not(office):
    rows = [change(name=name, roll=f"CS2500{n}", email=f"s{n}@example.com")
            for n, name in enumerate(["आशा वर्मा", "ஆஷா", "José Núñez"], start=1)]
    message = "Name: Use English letters, because this name is printed on receipts and reports."
    response = upload(office, xlsx(*rows))
    assert reasons(response) == {2: [message], 3: [message]}
    confirm(office)
    assert list(User.objects.filter(user_type="Student").values_list("name", flat=True)) == ["José Núñez"]
