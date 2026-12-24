"""Every dashboard figure against a direct SQL query, and the two pages with and without data."""
import datetime
import re
from decimal import Decimal

import pytest
from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.urls import reverse

from academics.models import Subject
from attendance.models import Attendance, AttendanceSession
from attendance.summaries import Tally
from core.dashboard import office_numbers
from core.money import plain_rupees
from feedback.models import CollegeFeedback
from fees.models import FeeStructure
from fees.reports import CollectionReport
from fees.services import assign_fee, record_payment, set_terms
from results.models import GradeRule
from results.services import save_results
from students.services import create_student

from .made_up_college import LAST_DAY, build_college

pytestmark = pytest.mark.django_db


def page(client, name):
    return client.get(reverse(name)).content.decode()


def words(html):
    """The page as somebody reads it, without tags, scripts and extra spaces."""
    html = re.sub(r"<(script|style)\b.*?</\1>", " ", html, flags=re.S)
    return " ".join(re.sub(r"<[^>]+>", " ", html).replace("&#x27;", "'").split())


# ---------- The Admin's figures against SQL ----------


def test_people_and_courses(college, sql):
    numbers = office_numbers()
    assert (numbers["students"], numbers["inactive_students"]) == tuple(sql(
        "SELECT SUM(status = 'Active'), SUM(status <> 'Active') FROM students"
    )[0]) == (57, 3)
    assert numbers["departments"] == sql("SELECT COUNT(*) FROM departments WHERE status = 'Active'")[0][0] == 1
    assert numbers["courses"] == sql("SELECT COUNT(*) FROM courses WHERE status = 'Active'")[0][0] == 3


def test_the_last_day_with_sessions(college, sql):
    day = office_numbers()["day"]
    assert day.date == LAST_DAY == datetime.date.fromisoformat(sql("SELECT MAX(session_date) FROM attendance_sessions")[0][0])
    present, marks, sessions = sql(
        "SELECT SUM(a.attendance_status = 'Present'), COUNT(*), COUNT(DISTINCT s.id) FROM attendance a "
        "JOIN attendance_sessions s ON s.id = a.session_id WHERE s.session_date = %s AND s.status = 'Closed'", LAST_DAY,
    )[0]
    assert (day.total, day.closed) == (Tally(present, marks), sessions)
    assert day.absent == marks - present


def test_the_attendance_of_each_day_in_the_chart(college, sql):
    days = office_numbers()["days"]
    assert [(row.date, row.tally.attended, row.tally.conducted) for row in days] == sql(
        "SELECT s.session_date, SUM(a.attendance_status = 'Present'), COUNT(*) FROM attendance a "
        "JOIN attendance_sessions s ON s.id = a.session_id WHERE s.status = 'Closed' GROUP BY 1 ORDER BY 1"
    )
    assert len(days) == 4


def test_students_with_low_attendance(college, sql):
    numbers = office_numbers()
    low = sql(
        "SELECT p.roll_number, SUM(a.attendance_status = 'Present'), COUNT(*) FROM attendance a "
        "JOIN attendance_sessions s ON s.id = a.session_id JOIN subjects j ON j.id = s.subject_id "
        "JOIN students p ON p.id = a.student_id "
        "WHERE s.status = 'Closed' AND p.status = 'Active' AND s.semester = p.semester AND j.course_id = p.course_id "
        "GROUP BY p.id HAVING 100 * SUM(a.attendance_status = 'Present') < 75 * COUNT(*) "
        "ORDER BY 1.0 * SUM(a.attendance_status = 'Present') / COUNT(*), p.roll_number"
    )
    assert numbers["low_count"] == len(low) > 5
    assert [(row.roll_number, row.tally.attended, row.tally.conducted) for row in numbers["low"]] == low[:5]


def test_money_collected_and_pending(college, paise):
    fees = office_numbers()["fees"]
    collected, net = paise("amount_paid", "fee_payments"), paise("net_amount", "student_fees")
    assert isinstance(fees.paid, Decimal) and isinstance(fees.pending, Decimal)
    assert (fees.paid * 100, fees.pending * 100) == (collected, net - collected)
    assert 0 < fees.overdue < fees.pending


def test_money_collected_by_cash_upi_and_bank(college, paise, sql):
    numbers = office_numbers()
    modes = numbers["paid_by"]
    assert list(modes) == ["Cash", "UPI", "Bank"]
    for mode, amount in modes.items():
        assert isinstance(amount, Decimal)
        assert amount * 100 == paise("amount_paid", f"fee_payments WHERE payment_mode = '{mode}'") > 0
    assert sum(modes.values()) == numbers["fees"].paid
    report = {figure.label: figure.value for figure in CollectionReport({}).figures}
    assert modes == {mode: report[mode] for mode in modes}


def test_pass_and_fail_of_each_semester(college, sql):
    assert [(row["semester"], row["passed"], row["failed"]) for row in office_numbers()["outcomes"]] == sql(
        "SELECT semester, SUM(result = 'Pass'), SUM(result = 'Fail') FROM exam_results GROUP BY semester ORDER BY semester"
    )


def test_rating_and_papers(college, sql):
    numbers = office_numbers()
    total, students = sql(
        "SELECT SUM(rating), COUNT(*) FROM college_feedback WHERE id IN (SELECT MAX(id) FROM college_feedback GROUP BY student_id)"
    )[0]
    assert (numbers["rating"].average, numbers["rating"].students) == (10 * total // students / 10, students)
    assert (numbers["papers"], numbers["approved_papers"]) == tuple(sql(
        "SELECT COUNT(*), SUM(status = 'Approved') FROM question_papers"
    )[0]) == (5, 2)


def test_every_figure_is_in_the_page_before_any_script_runs(college, office):
    numbers, text = office_numbers(), words(page(office, "admin_dashboard"))
    for figure in (
        "57 Students", "1 Department", "3 Courses", "3 inactive students are not counted",
        f"{numbers['day'].total.attended} Present", f"{numbers['day'].absent} Absent",
        plain_rupees(numbers["fees"].paid), plain_rupees(numbers["fees"].pending),
        *(f"{mode} {plain_rupees(amount)}" for mode, amount in numbers["paid_by"].items()), f"{numbers['rating'].average} of 5",
        "5 generated", "Approved 2", "Drafts 3", "Questions in the bank 0", f"{numbers['low_count']} students below 75%",
    ):
        assert figure in text, figure


def test_each_card_links_to_its_full_page(college, office):
    html = page(office, "admin_dashboard")
    for name in ("student_list", "academics", "course_list", "attendance_low", "fees", "results", "feedback", "paper_list"):
        assert f'href="{reverse(name)}"' in html, name
    assert f'href="{reverse("attendance_daily")}?date=2026-12-18"' in html


def test_the_pass_card_says_what_it_counts(college, office, sql):
    text = words(page(office, "admin_dashboard"))
    passed, failed = sql("SELECT SUM(result = 'Pass'), SUM(result = 'Fail') FROM exam_results")[0]
    assert "Counts subject results, not students" in text and "Counts one mark for each student in each session" in text
    assert f"{passed} passed" in text and f"{failed} failed" in text


# ---------- Today ----------


def hold(admin, subject, marks, *, day, status="Closed"):
    session = AttendanceSession.objects.create(
        subject=subject, semester=subject.semester, section="A", session_date=day, status=status, created_by=admin,
        source="Manual",
    )
    for student, mark in marks.items():
        Attendance.objects.create(session=session, student=student, attendance_status=mark, recognition_method="Manual")
    return session


def test_a_day_without_sessions_says_so_and_shows_the_last_one(college, office):
    text = words(page(office, "admin_dashboard"))
    assert "No sessions today" in text and "18 December 2026" in text
    assert not AttendanceSession.objects.filter(session_date="2026-12-24").exists()


def test_today_is_shown_when_there_was_a_session(office, admin, student, subject, today):
    hold(admin, subject, {student: "Present"}, day=today)
    text = words(page(office, "admin_dashboard"))
    assert "No sessions today" not in text and "1 Present" in text and "0 Absent" in text


def test_an_open_session_does_not_count_yet(office, admin, student, subject, today):
    hold(admin, subject, {student: "Present"}, day=today - datetime.timedelta(days=1))
    hold(admin, subject, {student: "Present"}, day=today, status="Open")
    day = office_numbers()["day"]
    assert (day.date, day.closed, day.open) == (today, 0, 1)
    text = words(page(office, "admin_dashboard"))
    assert "1 session is still open" in text and "0 Present" not in text


def test_today_is_the_date_in_india(admin, student, subject, monkeypatch):
    """At 19:00 in London in winter it is already the next day in India."""
    from django.utils import timezone

    late = datetime.datetime(2026, 12, 23, 19, 0, tzinfo=datetime.UTC)
    monkeypatch.setattr(timezone, "now", lambda: late)
    hold(admin, subject, {student: "Present"}, day=datetime.date(2026, 12, 24))
    day = office_numbers()["day"]
    assert day.date == datetime.date(2026, 12, 24) and day.is_today


def test_a_session_after_today_is_not_the_last_day(admin, student, subject, today):
    hold(admin, subject, {student: "Present"}, day=today - datetime.timedelta(days=2))
    hold(admin, subject, {student: "Present"}, day=today + datetime.timedelta(days=2))
    numbers = office_numbers()
    assert numbers["day"].date == today - datetime.timedelta(days=2) and len(numbers["days"]) == 1


# ---------- An empty college, and a big one ----------


def test_an_empty_college_has_helpful_cards(office):
    text = words(page(office, "admin_dashboard"))
    for sentence in ("No sessions yet", "No fees assigned yet", "No results yet", "No ratings yet", "No question papers yet"):
        assert sentence in text, sentence
    assert "None" not in text and "0.0%" not in text


def test_2000_students_need_as_many_queries_as_60(office, admin, today):
    names = ("admin_dashboard", "reports", "report_collection", "report_pending", "report_results", "audit_log")

    def queries():
        counts = {}
        for name in names:
            with CaptureQueriesContext(connection) as found:
                assert office.get(reverse(name)).status_code == 200
            counts[name] = len(found)
        return counts

    build_college(admin, 60)
    small = queries()
    build_college(admin, 1940, prefix="S")
    assert queries() == small


# ---------- The student's dashboard ----------


def test_a_new_student_gets_a_helpful_page(me):
    text = words(page(me, "student_dashboard"))
    assert "Nothing here yet" in text and "Your profile" in text
    for zero in ("0%", "0.0%", "₹0.00", "0 of 0", "None"):
        assert zero not in text, zero


@pytest.fixture
def other(course):
    return create_student(
        roll_number="0099", name="Ravi Rao", email="ravi@example.com", course=course, semester=3, section="A",
        academic_year="2026-27", admission_year=2025,
    )[0]


@pytest.fixture
def fee(admin, student, other, course, today):
    """₹30,000 less ₹5,000: ₹10,000 by 30 November and ₹15,000 by 31 January. Only the first student has instalments."""
    structure = FeeStructure.objects.create(
        course=course, academic_year="2026-27", semester=3, fee_type="Tuition fee", amount=Decimal("30000.00")
    )
    own, foreign = assign_fee(structure, [student, other], due_date=datetime.date(2027, 3, 31), by=admin)
    set_terms(own, concession=Decimal("5000"), due_date=None, reason="Merit", by=admin, installments=[
        (Decimal("10000"), datetime.date(2026, 11, 30)), (Decimal("15000"), datetime.date(2027, 1, 31)),
    ])
    record_payment(foreign, amount=Decimal("777.77"), mode="Cash", payment_date=datetime.date(2026, 12, 1), by=admin)
    return own


@pytest.fixture
def rules(db):
    return GradeRule.objects.bulk_create([
        GradeRule(grade="P", min_percent=40, grade_points=5), GradeRule(grade="F", min_percent=0, grade_points=0)
    ])


def test_a_student_sees_the_next_fee_due(me, fee, admin):
    text = words(page(me, "student_dashboard"))
    assert "₹10,000 " in text and "30 November 2026" in text and "Overdue" in text and "Tuition fee" in text
    record_payment(fee, amount=Decimal("10000"), mode="Cash", payment_date=datetime.date(2026, 12, 2), by=admin)
    text = words(page(me, "student_dashboard"))
    assert "₹15,000 " in text and "31 January 2027" in text and "Overdue" not in text
    record_payment(fee, amount=Decimal("15000"), mode="Cash", payment_date=datetime.date(2026, 12, 2), by=admin)
    assert "Everything is paid" in words(page(me, "student_dashboard"))


def test_a_dashboard_keeps_the_paise_when_there_are_any(me, office, fee, admin):
    record_payment(fee, amount=Decimal("0.50"), mode="Cash", payment_date=datetime.date(2026, 12, 2), by=admin)
    text = words(page(office, "admin_dashboard"))
    assert "₹778.27" in text and "Cash ₹778.27" in text and "UPI ₹0 " in text and ".00" not in text


def test_a_student_is_warned_about_a_shortage(me, admin, student, subject, today):
    for number, mark in enumerate(["Present", "Present", "Present", "Absent", "Absent"]):
        hold(admin, subject, {student: mark}, day=today - datetime.timedelta(days=number))
    text = words(page(me, "student_dashboard"))
    assert "60.0%" in text and "Present in 3 of 5 classes" in text and "Low attendance" in text
    assert "Come to the next 3 classes in a row to reach 75%." in text


def test_a_student_sees_the_latest_semester_only(me, admin, student, course, rules):
    first, second = (
        Subject.objects.create(course=course, semester=number, subject_code=f"CS{number}01", subject_name=name, credits=4)
        for number, name in ((1, "Programming"), (2, "Networks"))
    )
    save_results([(student, first, Decimal(20), Decimal(50)), (student, second, Decimal(10), Decimal(12))], by=admin)
    text = words(page(me, "student_dashboard"))
    assert "Semester 2" in text and "Networks" in text and "Fail" in text and "Programming" not in text
    assert "0 of 1 subject passed" in text


def test_a_student_sees_only_own_data(me, admin, student, other, subject, fee, rules, today):
    hold(admin, subject, {student: "Present", other: "Absent"}, day=today)
    save_results([(other, subject, Decimal(11), Decimal(13))], by=admin)
    CollegeFeedback.objects.create(student=other, rating=1, feedback_text="Not mine")
    text = words(page(me, "student_dashboard"))
    assert "100.0%" in text and "Present in 1 of 1 class" in text
    for foreign in ("Ravi Rao", "0099", "777.77", "Not mine", "Data Structures"):
        assert foreign not in text, foreign
    assert "No results yet" in text  # the others have some, but this student doesn't
