"""Attendance import, always with real .xlsx files sent through the page."""
import datetime
import io

import openpyxl
import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from django.urls import reverse
from django.utils import timezone

from academics.models import Course, Subject
from attendance.models import Attendance, AttendanceSession
from attendance.services import close_session, mark_by_hand, start_session
from core.models import AuditLog, Status
from students.services import set_student_status

pytestmark = pytest.mark.django_db

HEADINGS = ["Roll Number", "Subject Code", "Date", "Attendance Status"]
GOOD = ["0012", "CS301", "17/12/2026", "Present"]
DAY = datetime.date(2026, 12, 17)


@pytest.fixture(autouse=True)
def fixed_today(monkeypatch):
    monkeypatch.setattr(timezone, "localdate", lambda: datetime.date(2026, 12, 24))


@pytest.fixture
def office(client, admin, subject, student):
    client.force_login(admin)
    return client


def xlsx(*rows, headings=HEADINGS):
    book = openpyxl.Workbook()
    for row in [headings, *rows]:
        book.active.append(row)
    file = io.BytesIO()
    book.save(file)
    return SimpleUploadedFile("attendance.xlsx", file.getvalue())


def change(**values):
    return [values.get(heading.split()[0].lower(), cell) for heading, cell in zip(HEADINGS, GOOD)]


def upload(client, *rows, **options):
    return client.post(
        reverse("attendance_import"), {"action": "check", "file": xlsx(*rows, **options)}, follow=True
    )


def confirm(client):
    return client.post(reverse("attendance_import"), {"action": "import"})


def reasons(response):
    return {row.number: row.reasons for row in response.context["result"].bad}


def test_a_good_file_makes_one_closed_session_for_each_subject_date_and_section(office, admin, course, add_student):
    add_student("CS2")
    add_student("CS3", section="B")
    Subject.objects.create(course=course, semester=3, subject_code="CS302", subject_name="Databases", credits=4)
    response = upload(
        office, GOOD, change(roll="cs2", subject="cs301", attendance=" ABSENT "), change(roll="CS3"),
        change(subject="CS302"), change(date="18/12/2026"),
    )
    assert reasons(response) == {} and not AttendanceSession.objects.exists()

    html = confirm(office).content.decode()

    assert "5 attendance marks added" in html
    sessions = AttendanceSession.objects.order_by("session_date", "subject__subject_code", "section")
    assert [(s.subject.subject_code, s.section, s.session_date.day, s.attendance.count()) for s in sessions] == [
        ("CS301", "A", 17, 2), ("CS301", "B", 17, 1), ("CS302", "A", 17, 1), ("CS301", "A", 18, 1),
    ]
    first = sessions[0]
    assert (first.status, first.source, first.start_time, first.semester) == ("Closed", "Excel", None, 3)
    assert (first.created_by, first.require_liveness) == (admin, False)
    marks = first.attendance.values_list("student__roll_number", "attendance_status", "recognition_method", "confidence_score")
    assert set(marks) == {("0012", "Present", "Excel", None), ("CS2", "Absent", "Excel", None)}
    assert AuditLog.objects.get(action="Excel imported").new_value == {"file": "attendance.xlsx", "added": 5, "left_out": 0}


@pytest.mark.parametrize(
    "date",
    [datetime.datetime(2026, 12, 17), datetime.date(2026, 12, 17), "2026-12-17", "17/12/2026", "17-12-2026"],
)
def test_every_accepted_date_shape_is_the_same_day(office, date):
    html = upload(office, change(date=date)).content.decode()
    assert "17/12/2026" in html and "00:00:00" not in html
    confirm(office)
    assert AttendanceSession.objects.get().session_date == DAY


def test_the_day_always_comes_first(office):
    upload(office, change(date="05/11/2026"))
    confirm(office)
    assert AttendanceSession.objects.get().session_date == datetime.date(2026, 11, 5)


def test_each_bad_row_shows_its_reason(office, course, add_student, admin):
    Subject.objects.create(course=course, semester=1, subject_code="CS101", subject_name="Programming", credits=4)
    Subject.objects.create(
        course=course, semester=3, subject_code="CS303", subject_name="Old", credits=4, status=Status.INACTIVE
    )
    other_course = Course.objects.create(
        department=course.department, course_name="B.Sc", duration=3, total_semesters=6
    )
    Subject.objects.create(course=other_course, semester=3, subject_code="DS301", subject_name="Statistics", credits=4)
    set_student_status(add_student("CS5"), active=False, by=admin)
    response = upload(
        office,
        change(roll="12"),
        change(roll="CS99"),
        change(roll="CS5"),
        change(subject="DS301"),
        change(subject="CS101"),
        change(subject="CS303"),
        change(date="12/17/2026"),
        change(date="25/12/2026"),
        change(date="17/12/2016"),
        change(attendance="Late"),
        change(attendance=None, date="18/12/2026"),
        change(date="24/12/2026"),
    )
    assert reasons(response) == {
        2: ["Roll number 12 was not found. If it starts with zeros, format the column as Text."],
        3: ["Roll number CS99 was not found."],
        4: ["CS5 is an inactive student."],
        5: ["Subject DS301 was not found in B.Tech CSE."],
        6: ["CS101 is taught in semester 1, but 0012 is in semester 3."],
        7: ["Subject CS303 is inactive."],
        8: ["Date 12/17/2026 can't be read. Write it like 17/12/2026, with the day first."],
        9: ["Date 25/12/2026 is in the future."],
        10: ["Date 17/12/2016 is before 0012 joined in 2025."],
        11: ["Attendance Status is Late. Write Present or Absent."],
        12: ["Attendance Status is empty."],
    }
    assert [row.number for row in response.context["result"].good] == [13]  # today is allowed


def test_the_same_student_may_repeat_but_not_for_one_subject_and_date(office):
    response = upload(office, GOOD, change(date="18/12/2026"), change(date="2026-12-17", attendance="Absent"))
    assert reasons(response) == {
        2: ["0012 also has a mark for CS301 on 17/12/2026 in row 4."],
        4: ["0012 also has a mark for CS301 on 17/12/2026 in row 2."],
    }


def test_marks_are_added_to_a_session_that_exists_but_never_change_one(office, admin, subject, student, add_student):
    monday = start_session(subject, "A", require_liveness=True, by=admin)[0]
    mark_by_hand(monday, student, "Absent", "Sick", by=admin)
    close_session(monday)
    AttendanceSession.objects.update(session_date=DAY)
    add_student("CS2")

    response = upload(office, GOOD, change(roll="CS2"))
    assert reasons(response) == {2: ["0012 is already marked for CS301 on 17/12/2026."]}
    confirm(office)

    assert AttendanceSession.objects.count() == 1
    assert dict(monday.attendance.values_list("student__roll_number", "attendance_status")) == {
        "0012": "Absent", "CS2": "Present",
    }


def test_already_marked_counts_every_session_of_that_day(office, admin, subject, student, add_student):
    """A class can meet twice in one day, and the file can't say which of the two it means."""
    empty, full = [
        AttendanceSession.objects.create(
            subject=subject, semester=3, section="A", session_date=DAY, status="Closed", created_by=admin
        )
        for _ in range(2)
    ]
    Attendance.objects.create(session=full, student=student, attendance_status="Present", recognition_method="Manual")
    assert reasons(upload(office, GOOD)) == {2: ["0012 is already marked for CS301 on 17/12/2026."]}
    assert not empty.attendance.exists()


def test_an_open_session_has_to_be_closed_first(office, admin, subject):
    session = start_session(subject, "A", require_liveness=True, by=admin)[0]
    AttendanceSession.objects.update(session_date=DAY)
    assert reasons(upload(office, GOOD)) == {
        2: ["CS301 for section A on 17/12/2026 is still open. Close that session first."]
    }
    close_session(session)


def test_confirming_checks_again(office, admin, subject, student):
    upload(office, GOOD)
    session = AttendanceSession.objects.create(
        subject=subject, semester=3, section="A", session_date=DAY, status="Closed", created_by=admin
    )
    Attendance.objects.create(session=session, student=student, attendance_status="Absent", recognition_method="Manual")
    assert confirm(office).status_code == 302
    assert Attendance.objects.get().attendance_status == "Absent"


def test_codes_that_lost_their_zeros_and_missing_columns(office):
    book = openpyxl.load_workbook(xlsx(change(roll=12)))
    book.active["A2"].number_format = "0000"
    file = io.BytesIO()
    book.save(file)
    response = office.post(
        reverse("attendance_import"),
        {"action": "check", "file": SimpleUploadedFile("attendance.xlsx", file.getvalue())}, follow=True,
    )
    assert "Roll Number shows zeros in front" in reasons(response)[2][0]
    office.post(reverse("attendance_import"), {"action": "cancel"})
    html = upload(office, GOOD[:2] + GOOD[3:], headings=HEADINGS[:2] + HEADINGS[3:]).content.decode()
    assert "This column is missing: Date." in html


def test_checking_does_not_run_a_query_per_row(office, add_student, django_assert_max_num_queries):
    rows = [change(roll=add_student(f"CS{number}").roll_number) for number in range(40)]
    upload(office, *rows)
    with django_assert_max_num_queries(12):
        assert "40 rows are ready" in office.get(reverse("attendance_import")).content.decode()
    with django_assert_max_num_queries(20):
        confirm(office)
    assert Attendance.objects.count() == 40


def test_the_attendance_page_links_to_the_upload(office):
    assert reverse("attendance_import") in office.get(reverse("attendance")).content.decode()


def test_the_template_has_the_required_columns(office):
    response = office.get(reverse("attendance_template"))
    assert 'filename="attendance-template.xlsx"' in response["Content-Disposition"]
    sheet = openpyxl.load_workbook(io.BytesIO(response.content)).active
    assert [cell.value for cell in sheet[1]] == HEADINGS
