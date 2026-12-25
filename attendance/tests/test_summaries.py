"""Percentages, the low attendance list, and the pages that show them."""
import datetime

import pytest
from django.core.exceptions import ImproperlyConfigured
from django.db.models import Q
from django.urls import reverse

from academics.models import Subject
from attendance.models import Attendance, AttendanceSession
from attendance.services import classes_needed
from attendance.summaries import Tally, low_attendance, overall_tally, recent_days, subject_tallies, with_tallies
from config.settings import whole_percent
from students.models import Student
from students.services import set_student_status, update_student

pytestmark = pytest.mark.django_db

MONDAY = datetime.date(2026, 12, 14)
P, A = "Present", "Absent"


@pytest.fixture(autouse=True)
def limit(settings):
    settings.LOW_ATTENDANCE_PERCENT = 75


@pytest.fixture
def hold(admin):
    """hold(subject, {student: "PPA"}) holds three closed classes on three days. A space is no mark."""

    def hold(subject, marks, *, status="Closed", section="A", first_day=MONDAY):
        sessions = []
        for number in range(max(len(text) for text in marks.values())):
            session = AttendanceSession.objects.create(
                subject=subject, semester=subject.semester, section=section, status=status, created_by=admin,
                session_date=first_day + datetime.timedelta(days=number), start_time=datetime.time(9, 30),
            )
            sessions.append(session)
            for student, text in marks.items():
                letter = text[number:number + 1].strip()
                if letter:
                    Attendance.objects.create(
                        session=session, student=student, attendance_status=P if letter == "P" else A,
                        recognition_method="Manual",
                    )
        return sessions

    return hold


@pytest.fixture
def databases(course):
    return Subject.objects.create(course=course, semester=3, subject_code="CS302", subject_name="Databases", credits=4)


# ---------- The numbers ----------


@pytest.mark.parametrize(
    ("attended", "conducted", "percent", "is_low"),
    [(3, 4, 75.0, False), (20, 32, 62.5, True), (0, 5, 0.0, True), (5, 5, 100.0, False), (0, 0, None, False),
     (2999, 4000, 74.9, True), (2, 3, 66.6, True)],
)
def test_percentages_never_round_up_to_the_limit(attended, conducted, percent, is_low):
    tally = Tally(attended, conducted)
    assert (tally.percent, tally.is_low) == (percent, is_low)


@pytest.mark.parametrize(
    ("attended", "conducted", "limit", "needed"),
    [(20, 32, 75, 16), (2, 3, 75, 1), (0, 1, 75, 3), (3, 4, 75, 0), (4, 4, 75, 0), (0, 0, 75, 0),
     (3, 4, 100, None), (4, 4, 100, 0)],
)
def test_classes_needed_to_reach_the_limit(attended, conducted, limit, needed):
    assert classes_needed(attended, conducted, limit) == needed


def test_classes_needed_agrees_with_counting_one_class_at_a_time():
    for limit in (1, 50, 75, 80, 99):
        for conducted in range(41):
            for attended in range(conducted + 1):
                more = 0
                while 100 * (attended + more) < limit * (conducted + more):
                    more += 1
                assert classes_needed(attended, conducted, limit) == more


def test_only_closed_classes_with_a_mark_count(student, subject, hold, add_student):
    late = add_student("CS2")
    hold(subject, {student: "PPA", late: "  P"})
    hold(subject, {student: "AA"}, status="Open")
    assert overall_tally(student) == Tally(2, 3)
    assert overall_tally(late) == Tally(1, 1)  # nobody is marked down for classes before they joined
    assert overall_tally(add_student("CS3")) == Tally(0, 0)


def test_the_overall_percentage_uses_the_current_semester_only(student, course, subject, hold):
    old = Subject.objects.create(course=course, semester=1, subject_code="CS101", subject_name="C", credits=4)
    hold(old, {student: "AAAA"})
    hold(subject, {student: "PP"})
    assert overall_tally(student) == Tally(2, 2)
    assert [subject.subject_code for subject, _ in subject_tallies(student)] == ["CS301"]


def test_every_subject_of_the_semester_is_listed_even_without_classes(student, subject, databases, hold, course):
    Subject.objects.create(
        course=course, semester=3, subject_code="CS309", subject_name="Dropped", credits=4, status="Inactive"
    )
    hold(subject, {student: "PPA"})
    assert subject_tallies(student) == [(subject, Tally(2, 3)), (databases, Tally(0, 0))]


def test_an_inactive_subject_stays_listed_when_it_has_marks(student, subject, hold):
    hold(subject, {student: "P"})
    Subject.objects.update(status="Inactive")
    assert subject_tallies(student) == [(subject, Tally(1, 1))]


def test_the_low_list_has_active_students_below_the_limit_lowest_first(student, subject, databases, hold, add_student, admin):
    at_limit, lowest, gone, unmarked = (add_student(f"CS{number}") for number in range(2, 6))
    hold(subject, {student: "PPAA", at_limit: "PPPA", lowest: "AAAA", gone: "AAAA"})
    hold(databases, {student: "P"})
    set_student_status(gone, active=False, by=admin)
    found = low_attendance()
    assert [(row.roll_number, row.tally) for row in found] == [("CS3", Tally(0, 4)), ("0012", Tally(3, 5))]
    assert unmarked not in found


def test_the_low_list_ignores_older_semesters(student, subject, hold, admin):
    hold(subject, {student: "AAAA"})
    update_student(student, {"semester": 4}, by=admin)
    assert list(low_attendance()) == []


@pytest.mark.parametrize("text", ["0", "101", "72.5", "0.75", "many"])
def test_a_limit_that_makes_no_sense_stops_the_app(monkeypatch, text):
    monkeypatch.setenv("LOW_ATTENDANCE_PERCENT", text)
    with pytest.raises(ImproperlyConfigured, match="LOW_ATTENDANCE_PERCENT"):
        whole_percent("LOW_ATTENDANCE_PERCENT")


# ---------- Admin pages ----------


@pytest.fixture
def office(client, admin):
    client.force_login(admin)
    return client


def test_the_daily_view_shows_the_classes_of_one_day(office, student, subject, databases, hold, add_student):
    other = add_student("CS2")
    hold(subject, {student: "PA", other: "AA"})
    hold(databases, {student: "P"}, status="Open")
    response = office.get(reverse("attendance_daily"), {"date": "2026-12-14"})
    assert response.context["total"] == Tally(1, 2)  # the open class is listed, but doesn't count yet
    assert [(row.subject.subject_code, row.tally) for row in response.context["sessions"]] == [
        ("CS301", Tally(1, 2)), ("CS302", Tally(1, 1)),
    ]
    assert response.context["next_day"] == datetime.date(2026, 12, 15) and response.context["previous_day"] is None


def test_the_daily_view_opens_today_and_survives_a_wrong_date(office, subject, student, hold, monkeypatch):
    from django.utils import timezone

    monkeypatch.setattr(timezone, "localdate", lambda: datetime.date(2026, 12, 20))
    hold(subject, {student: "P"})
    for query in ({}, {"date": "2026-13-45"}, {"date": ""}):
        response = office.get(reverse("attendance_daily"), query)
        assert response.context["day"] == datetime.date(2026, 12, 20)
        assert response.context["previous_day"] == MONDAY
        assert "No classes on 20 December 2026" in response.content.decode()


def test_the_subject_view_has_one_row_for_each_class(office, student, subject, databases, hold, add_student, admin):
    low, other_section, gone = add_student("CS2"), add_student("CS3", section="B"), add_student("CS4")
    hold(subject, {student: "PPPP", low: "PAAA", gone: "AAAA"})
    hold(subject, {other_section: "PP"}, section="B")
    set_student_status(gone, active=False, by=admin)
    rows = office.get(reverse("attendance_subjects")).context["page_obj"]
    assert [(row["subject"].subject_code, row["section"], row["classes"], row["tally"], row["low"]) for row in rows] == [
        ("CS301", "A", 4, Tally(5, 8), 1), ("CS301", "B", 2, Tally(2, 2), 0),
    ]
    assert not office.get(reverse("attendance_subjects"), {"q": "databases"}).context["page_obj"].object_list


def test_the_page_of_one_class_lists_its_students(office, student, subject, hold, add_student):
    low = add_student("CS2", name="Ravi Rao")
    hold(subject, {student: "PPPP", low: "PAAA"})
    response = office.get(reverse("attendance_class", args=[subject.pk, "A"]))
    assert [(row.roll_number, row.tally) for row in response.context["page_obj"]] == [
        ("0012", Tally(4, 4)), ("CS2", Tally(1, 4)),
    ]
    html = response.content.decode()
    assert "25.0%" in html and html.count("Low attendance") >= 1
    assert office.get(reverse("attendance_class", args=[subject.pk, "Z"])).status_code == 404


def test_the_low_attendance_page_filters_by_class(office, student, subject, hold, course):
    hold(subject, {student: "PAAA"})
    url = reverse("attendance_low")
    html = office.get(url).content.decode()
    assert "Asha Verma" in html and "25.0%" in html and "below 75%" in html
    assert "Asha Verma" not in office.get(url, {"semester": 1}).content.decode()
    assert "Asha Verma" in office.get(url, {"q": "0012", "course": course.pk}).content.decode()


def test_the_student_page_of_the_office_shows_attendance(office, student, subject, hold):
    url = reverse("student_detail", args=[student.pk])
    assert "No classes yet" in office.get(url).content.decode()
    hold(subject, {student: "PAAA"})
    html = office.get(url).content.decode()
    assert "25.0%" in html and "Data Structures" in html


def test_long_lists_do_not_run_a_query_per_row(office, student, subject, databases, hold, add_student, django_assert_max_num_queries):
    everyone = {add_student(f"CS{number}"): "PAA" for number in range(20)} | {student: "PPP"}
    hold(subject, everyone)
    hold(databases, everyone)
    for name, args in [("attendance_daily", []), ("attendance_subjects", []), ("attendance_low", []),
                       ("attendance_class", [subject.pk, "A"])]:
        with django_assert_max_num_queries(12):
            assert office.get(reverse(name, args=args), {"date": "2026-12-14"} if name == "attendance_daily" else {}).status_code == 200


# ---------- The student's own pages ----------


@pytest.fixture
def me(client, student):
    client.force_login(student.user)
    return client


def test_a_student_sees_the_overall_and_subject_percentages(me, student, subject, databases, hold, add_student):
    hold(subject, {student: "PPPA", add_student("CS2", name="Ravi Rao"): "AAAA"})
    response = me.get(reverse("my_attendance"))
    assert response.context["overall"] == Tally(3, 4)
    assert response.context["subjects"] == [(subject, Tally(3, 4)), (databases, Tally(0, 0))]
    html = response.content.decode()
    assert "75.0%" in html and "No classes yet" in html and "Ravi Rao" not in html
    assert "Low attendance" not in html


def test_a_student_is_told_about_a_shortage(me, student, subject, hold):
    hold(subject, {student: "PAAA"})
    html = me.get(reverse("my_attendance")).content.decode()
    assert "Low attendance" in html and "75%" in html


def test_a_student_sees_how_many_classes_bring_them_back(me, student, subject, databases, hold):
    hold(subject, {student: "PPPAA"})  # 3 of 5
    hold(databases, {student: "PPA"})  # 2 of 3, so 5 of 8 overall
    page = me.get(reverse("my_attendance")).content.decode()
    assert "Come to the next 4 classes in a row to reach 75%." in page
    assert "Needs the next 3 classes in a row" in page and "Needs the next class<" in page


def test_nobody_above_the_limit_is_told_about_classes(me, student, subject, hold):
    hold(subject, {student: "PPPPA"})
    page = me.get(reverse("my_attendance")).content.decode()
    assert "in a row" not in page and "Needs the next" not in page and "can skip" not in page


def test_a_limit_of_100_can_not_be_reached_after_missing_a_class(me, student, subject, hold, settings):
    settings.LOW_ATTENDANCE_PERCENT = 100
    hold(subject, {student: "PPA"})
    page = me.get(reverse("my_attendance")).content.decode()
    assert "100% can&#x27;t be reached again this semester." in page and "None" not in page


def test_a_student_sees_whether_a_face_is_registered(me, student, enrol):
    url = reverse("my_attendance")
    assert "Not registered" in me.get(url).content.decode()
    enrol(student, 1)
    html = me.get(url).content.decode()
    assert "Not registered" not in html and "Registered" in html


def test_a_student_sees_each_day_newest_first(me, student, subject, databases, hold, add_student):
    hold(subject, {student: "PA", add_student("CS2"): "PP"})
    hold(databases, {student: "P"}, status="Open")
    response = me.get(reverse("my_attendance_days"))
    assert [(mark.session.session_date.day, mark.attendance_status) for mark in response.context["page_obj"]] == [
        (15, A), (14, P),
    ]


# ---------- Days, for the dashboard ----------


def test_the_days_count_closed_classes_oldest_first(student, subject, databases, hold):
    hold(subject, {student: "PAP"})
    hold(databases, {student: "PP"})
    hold(databases, {student: "P"}, status="Open", first_day=MONDAY + datetime.timedelta(days=7))
    days = recent_days(MONDAY + datetime.timedelta(days=30), limit=2)
    assert [(day.date.day, day.tally) for day in days] == [(15, Tally(1, 2)), (16, Tally(1, 1))]


def test_a_report_can_ask_for_a_part_of_the_classes(student, subject, databases, hold, add_student):
    add_student("CS2")
    hold(subject, {student: "PAP"})
    hold(databases, {student: "PP"})
    first_two = with_tallies(Student.objects.all(), Q(attendance__session__session_date__lte=datetime.date(2026, 12, 15)))
    assert [(row.roll_number, row.attended, row.conducted) for row in first_two.order_by("roll_number")] == [
        ("0012", 3, 4), ("CS2", 0, 0),
    ]
