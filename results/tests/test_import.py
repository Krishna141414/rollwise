"""Results import, always with real .xlsx files sent through the page."""
import io
from decimal import Decimal

import openpyxl
import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from django.urls import reverse

from academics.models import Course, Subject
from core.models import AuditLog
from results.models import ExamResult, GradeRule
from students.services import create_student

pytestmark = pytest.mark.django_db

HEADINGS = ["Roll Number", "Subject Code", "Semester", "Internal Marks", "External Marks"]
GOOD = ["0012", "CS301", 3, 22.5, 40]


@pytest.fixture
def office(client, admin, subject, student, rules):
    client.force_login(admin)
    return client


def xlsx(*rows, headings=HEADINGS):
    book = openpyxl.Workbook()
    for row in [headings, *rows]:
        book.active.append(row)
    file = io.BytesIO()
    book.save(file)
    return SimpleUploadedFile("results.xlsx", file.getvalue())


def change(**values):
    return [values.get(heading.split()[0].lower(), cell) for heading, cell in zip(HEADINGS, GOOD)]


def upload(client, *rows, update=False, **options):
    data = {"action": "check", "file": xlsx(*rows, **options)} | ({"update_existing": "on"} if update else {})
    return client.post(reverse("result_import"), data, follow=True)


def confirm(client, seen=""):
    return client.post(reverse("result_import"), {"action": "import", "seen": seen})


def reasons(response):
    return {row.number: row.reasons for row in response.context["result"].bad}


def test_a_good_file_is_saved_only_after_the_confirm_step(office, add_subject):
    add_subject("CS101", semester=1)
    response = upload(office, GOOD, change(subject="cs101", semester="1", internal="5", external="6.25"))
    assert reasons(response) == {} and not ExamResult.objects.exists()
    assert "2 results saved" in confirm(office).content.decode()
    rows = ExamResult.objects.order_by("semester").values_list("semester", "total_marks", "grade", "credits_earned", "result")
    assert list(rows) == [(1, Decimal("11.25"), "F", 0, "Fail"), (3, Decimal("62.5"), "B", 4, "Pass")]
    assert AuditLog.objects.get().new_value == {"file": "results.xlsx", "added": 2, "left_out": 0}


def test_a_missing_column_is_named(office):
    response = upload(office, GOOD[:3] + GOOD[4:], headings=HEADINGS[:3] + HEADINGS[4:])
    assert "This column is missing: Internal Marks." in response.content.decode()


@pytest.mark.parametrize(
    ("values", "reason"),
    [
        ({"roll": "12"}, "Roll number 12 was not found. If it starts with zeros, format the column as Text."),
        ({"subject": "CS999"}, "Subject CS999 was not found in B.Tech CSE."),
        ({"semester": 2}, "CS301 is a subject of semester 3, not 2."),
        ({"semester": "three"}, "Semester is three. Write a number such as 3."),
        ({"internal": -1}, "Internal Marks can't be negative."),
        ({"external": "-0.01"}, "External Marks can't be negative."),
        ({"internal": "absent"}, "Internal Marks is absent. Write a number such as 25 or 25.5."),
        ({"internal": "NaN"}, "Internal Marks is NaN. Write a number such as 25 or 25.5."),
        ({"external": "Infinity"}, "External Marks is Infinity. Write a number such as 25 or 25.5."),
        ({"external": "1e1"}, "External Marks is 1e1. Write a number such as 25 or 25.5."),
        ({"external": "٤٠"}, "External Marks is ٤٠. Write a number such as 25 or 25.5."),
        ({"internal": "22.555"}, "Internal Marks is 22.555. Use at most 2 decimal places."),
        ({"internal": 60, "external": 40.01}, "Internal and external marks add up to 100.01, but CS301 has 100 at most."),
        ({"internal": 99999999, "external": 1}, "Internal and external marks add up to 100000000, but CS301 has 100 at most."),
        ({"external": ""}, "External Marks is empty."),
    ],
)
def test_each_bad_row_shows_its_reason(office, values, reason):
    assert reasons(upload(office, change(**values))) == {2: [reason]}


def test_a_subject_is_found_inside_the_students_own_course(office, course):
    other = Course.objects.create(department=course.department, course_name="B.Sc", duration=3, total_semesters=6)
    same_code = Subject.objects.create(
        course=other, semester=2, subject_code="CS301", subject_name="Other", credits=2, maximum_marks=50, pass_marks=20
    )
    create_student(
        roll_number="SC1", name="Ravi Rao", email="sc1@example.com", course=other, semester=2, section="A",
        academic_year="2026-27", admission_year=2025,
    )
    response = upload(office, GOOD, change(roll="SC1", semester=2), change(roll="sc1", semester=2, internal=10, external=30))
    assert reasons(response)[3][0].endswith("but CS301 has 50 at most.")
    upload(office, GOOD, change(roll="sc1", semester=2, internal=10, external=30))
    confirm(office)
    assert ExamResult.objects.get(student__roll_number="SC1").subject == same_code
    assert ExamResult.objects.get(student__roll_number="0012").subject.course == course


def test_a_later_semester_is_refused(office, add_subject):
    add_subject("CS501", semester=5)
    assert reasons(upload(office, change(subject="CS501", semester=5))) == {
        2: ["CS501 is in semester 5, but 0012 is only in semester 3."]
    }


def test_the_same_student_and_subject_twice_refuses_both(office):
    response = upload(office, GOOD, change(subject="cs301", internal=1))
    assert reasons(response) == {
        2: ["0012 also has marks for CS301 in row 3."], 3: ["0012 also has marks for CS301 in row 2."],
    }
    confirm(office)
    assert not ExamResult.objects.exists()


def test_a_pass_that_lands_on_the_fail_grade_is_refused(office, subject):
    subject.pass_marks = 30
    subject.save()
    [reason] = reasons(upload(office, change(internal=10, external=25)))[2]
    assert reason.startswith("35 of 100 is a pass in CS301, but the grade rules give it F")
    GradeRule.objects.all().delete()
    assert "No grade rule covers 35%" in reasons(upload(office, change(internal=10, external=25)))[2][0]


# ---------- Results that exist already ----------


def test_saved_marks_are_refused_without_the_tick(office, give, student, subject):
    give(student, subject, "20", "30")
    assert reasons(upload(office, GOOD)) == {
        2: ["0012 already has 20 + 30 = 50 in CS301. Tick “Update existing marks” to change that."]
    }


def test_the_preview_shows_old_and_new_marks_before_saving(office, give, student, subject, add_subject, admin):
    result = give(student, subject, "20", "15")
    same = give(student, add_subject("CS302"), "30", "30")
    response = upload(office, GOOD, change(subject="CS302", internal=30, external="30.00"), update=True)
    assert [(row.number, row.data["result"].total_marks, row.data["grading"].total_marks) for row in response.context["changed"]] == [
        (2, 35, Decimal("62.5"))
    ]
    page = response.content.decode()
    assert "1 saved result changes" in page and "35" in page and "62.5" in page
    result.refresh_from_db()
    assert result.total_marks == 35 and not AuditLog.objects.exists()

    page = confirm(office, response.context["seen"]).content.decode()
    assert "1 changed" in page and "1 already had these marks" in page
    result.refresh_from_db(), same.refresh_from_db()
    assert (result.total_marks, result.grade, same.total_marks) == (Decimal("62.5"), "B", 60)
    row = AuditLog.objects.get(action="Marks changed")
    assert (row.old_value["total"], row.new_value["total"], row.user) == ("35.00", "62.50", admin)
    assert row.reason == "Excel upload"


def test_only_changes_that_were_on_the_screen_are_saved(office, give, student, subject, admin):
    response = upload(office, GOOD, update=True)  # a new result, so far
    assert response.context["changed"] == []
    result = give(student, subject, "1", "1")
    assert confirm(office).status_code == 302
    page = office.get(reverse("result_import"))
    assert "Saved marks changed while this page was open" in page.content.decode() and len(page.context["changed"]) == 1
    result.refresh_from_db()
    assert result.total_marks == 2
    confirm(office, page.context["seen"])
    result.refresh_from_db()
    assert result.total_marks == Decimal("62.5")


def test_cancel_saves_nothing(office):
    upload(office, GOOD)
    office.post(reverse("result_import"), {"action": "cancel"})
    assert confirm(office).status_code == 302 and not ExamResult.objects.exists()


def test_the_template_and_a_text_roll_number(office):
    book = openpyxl.load_workbook(io.BytesIO(office.get(reverse("result_template")).content))
    assert [cell.value for cell in book.active[1]] == HEADINGS
    assert reasons(upload(office, change(roll="0012"))) == {}


def test_many_rows_need_the_same_queries(office, course, rules, django_assert_max_num_queries):
    for number in range(20):
        create_student(
            roll_number=f"T{number}", name="Test Person", email=f"t{number}@example.com", course=course, semester=3,
            section="A", academic_year="2026-27", admission_year=2025,
        )
    rows = [change(roll=f"T{number}") for number in range(20)]
    with django_assert_max_num_queries(20):
        assert reasons(upload(office, *rows)) == {}
