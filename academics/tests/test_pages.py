from datetime import date

import pytest
from django.core.exceptions import ValidationError
from django.urls import reverse

from academics.forms import AcademicYearField, current_academic_year
from academics.models import Course, Department, Subject
from attendance.models import AttendanceSession
from core.models import AuditLog

pytestmark = pytest.mark.django_db


@pytest.fixture
def office(client, admin):
    client.force_login(admin)
    return client


@pytest.fixture
def details(course):
    return {
        "department": {"department_name": " Fine   Arts ", "description": "Music and drama."},
        "course": {
            "department": course.department_id, "course_name": "M.Tech  CSE", "duration": "2", "total_semesters": "4",
        },
        "subject": {
            "course": course.pk, "semester": "3", "subject_code": "cs 302", "subject_name": "Databases",
            "credits": "3.5", "maximum_marks": "100", "pass_marks": "40",
        },
    }


@pytest.mark.parametrize(
    ("kind", "list_name", "shown"),
    [("department", "academics", "Fine Arts"), ("course", "course_list", "M.Tech CSE"),
     ("subject", "subject_list", "CS302")],
)
def test_add_shows_up_in_the_list(office, details, kind, list_name, shown):
    response = office.post(reverse(f"{kind}_add"), details[kind], follow=True)
    assert response.redirect_chain[-1][0].startswith(reverse(list_name))
    html = response.content.decode()
    assert shown in html and f"{kind.title()} added." in html


def test_edit_changes_the_record(office, course, subject, details):
    office.post(reverse("department_edit", args=[course.department_id]), details["department"])
    office.post(reverse("course_edit", args=[course.pk]), details["course"])
    office.post(reverse("subject_edit", args=[subject.pk]), details["subject"])
    assert Department.objects.get().department_name == "Fine Arts"
    assert (Course.objects.get().course_name, Course.objects.get().total_semesters) == ("M.Tech CSE", 4)
    assert (Subject.objects.get().subject_code, str(Subject.objects.get().credits)) == ("CS302", "3.5")


@pytest.mark.parametrize("kind", ["department", "course", "subject"])
def test_deactivate_and_activate(office, subject, kind):
    record = {"department": subject.course.department, "course": subject.course, "subject": subject}[kind]
    url = reverse(f"{kind}_status", args=[record.pk])
    for status, word in (("Inactive", "deactivated"), ("Active", "activated")):
        response = office.post(url, {"status": status}, follow=True)
        record.refresh_from_db()
        assert record.status == status
        assert f"{kind.title()} {word}." in response.content.decode()
    assert office.post(url, {"status": "Gone"}).status_code == 400


@pytest.mark.parametrize(
    ("kind", "changes", "message"),
    [
        ("department", {"department_name": ""}, "Enter the department name."),
        ("department", {"department_name": "computer science"}, "computer science already exists."),
        ("course", {"department": ""}, "Choose the department."),
        ("course", {"course_name": "b.tech cse"}, "Computer Science already has b.tech cse."),
        ("course", {"total_semesters": "0"}, "Enter 1 or more."),
        ("subject", {"subject_code": "cs301"}, "B.Tech CSE already has a subject with the code CS301."),
        ("subject", {"semester": "9"}, "B.Tech CSE has only 8 semesters."),
        ("subject", {"pass_marks": "101"}, "Pass marks can&#x27;t be more than the maximum marks."),
        ("subject", {"credits": "-1"}, "Enter 0 or more."),
    ],
)
def test_mistakes_are_explained(office, subject, details, kind, changes, message):
    html = office.post(reverse(f"{kind}_add"), details[kind] | changes).content.decode()
    assert html.count(message) == 1
    assert (Department.objects.count(), Course.objects.count(), Subject.objects.count()) == (1, 1, 1)


def test_the_same_code_is_fine_in_another_course(office, course, subject, details):
    other = Course.objects.create(department=course.department, course_name="MCA", duration=2, total_semesters=4)
    office.post(reverse("subject_add"), details["subject"] | {"course": other.pk, "subject_code": "CS301"})
    assert Subject.objects.filter(subject_code="CS301").count() == 2


def test_a_course_cannot_become_shorter_than_its_subjects(office, course, subject, details):
    response = office.post(reverse("course_edit", args=[course.pk]), details["course"] | {"total_semesters": "2"})
    assert "This course has subjects in semester 3. Enter 3 or more." in response.content.decode()


def test_a_course_with_students_keeps_its_department(office, course, student, details):
    commerce = Department.objects.create(department_name="Commerce")
    response = office.post(reverse("course_edit", args=[course.pk]), details["course"] | {"department": commerce.pk})
    assert "This course has students, so its department can&#x27;t change." in response.content.decode()


def test_a_subject_with_attendance_keeps_its_course_and_semester(office, admin, subject, details):
    AttendanceSession.objects.create(
        subject=subject, semester=3, section="A", session_date=date(2026, 12, 1), created_by=admin
    )
    url = reverse("subject_edit", args=[subject.pk])
    response = office.post(url, details["subject"] | {"semester": "4"})
    assert "so its semester can&#x27;t change." in response.content.decode()
    assert office.post(url, details["subject"]).status_code == 302  # the name and marks still can


def test_inactive_parents_are_not_offered_but_a_record_keeps_its_own(office, course, subject):
    Department.objects.update(status="Inactive")
    Course.objects.update(status="Inactive")
    assert "Computer Science</option>" not in office.get(reverse("course_add")).content.decode()
    assert "Computer Science</option>" in office.get(reverse("course_edit", args=[course.pk])).content.decode()
    assert "B.Tech CSE</option>" not in office.get(reverse("subject_add")).content.decode()
    assert "B.Tech CSE</option>" in office.get(reverse("subject_edit", args=[subject.pk])).content.decode()


def test_subjects_can_be_filtered_by_course_and_semester(office, course, subject):
    Subject.objects.create(course=course, semester=1, subject_code="CS101", subject_name="Programming in C", credits=4)

    def found(**filters):
        page = office.get(reverse("subject_list"), filters)
        return [record.subject_code for record in page.context["page_obj"]]

    assert found() == ["CS101", "CS301"]
    assert found(course=course.pk, semester=3) == ["CS301"]
    assert found(q="programming") == ["CS101"]


def test_add_subject_starts_from_the_filtered_class(office, course):
    form = office.get(reverse("subject_add"), {"course": course.pk, "semester": 3}).context["form"]
    assert (form["course"].value(), form["semester"].value()) == (str(course.pk), "3")


@pytest.mark.parametrize(
    ("today", "year"), [(date(2026, 5, 31), "2025-26"), (date(2026, 6, 1), "2026-27"), (date(2099, 7, 1), "2099-00")]
)
def test_the_academic_year_starts_in_june(monkeypatch, today, year):
    monkeypatch.setattr("academics.forms.timezone.localdate", lambda: today)
    assert current_academic_year() == year
    assert AcademicYearField().clean(year) == year


@pytest.mark.parametrize("text", ["2026-28", "2026", "2026-2027", "26-27", "abcd-ef"])
def test_a_wrong_academic_year_is_refused(text):
    with pytest.raises(ValidationError, match="like 2026-27"):
        AcademicYearField().clean(text)


# ---------- Names are printed ----------

ENGLISH = "Use English letters, because this"
OTHER_SCRIPTS = ["हिन्दी", "ગુજરાતી", "বাংলা", "ਪੰਜਾਬੀ", "தமிழ்", "తెలుగు", "Physics हि", "भौतिकी १"]


@pytest.mark.parametrize("name", OTHER_SCRIPTS)
@pytest.mark.parametrize(
    ("kind", "field"),
    [("department", "department_name"), ("course", "course_name"), ("subject", "subject_name"), ("subject", "subject_code")],
)
def test_a_name_that_would_print_wrongly_is_refused(office, details, kind, field, name):
    html = office.post(reverse(f"{kind}_add"), details[kind] | {field: name}).content.decode()
    assert html.count(ENGLISH) == 1 and "is printed on receipts and reports." in html
    assert (Department.objects.count(), Course.objects.count(), Subject.objects.count()) == (1, 1, 0)


@pytest.mark.parametrize("name", ["Génie Électrique", "Études e\u0301", "Arts & Crafts – “Level 2”", "R&D (Year 1/2)"])
def test_accents_and_signs_stay_allowed_in_names(office, details, name):
    office.post(reverse("department_add"), details["department"] | {"department_name": name})
    assert Department.objects.filter(department_name=name.replace("e\u0301", "é")).exists()


def test_a_name_from_before_the_rule_stays_as_it_is(office, course, details):
    """The rest of the record can still be edited."""
    Department.objects.update(department_name="हिन्दी विभाग")
    url = reverse("department_edit", args=[course.department_id])
    assert office.post(url, {"department_name": "हिन्दी विभाग", "description": "New"}).status_code == 302
    assert (Department.objects.get().department_name, Department.objects.get().description) == ("हिन्दी विभाग", "New")
    assert ENGLISH in office.post(url, {"department_name": "हिन्दी", "description": ""}).content.decode()


# ---------- Audit log ----------


def logged():
    return [(row.action, row.target_type, row.old_value, row.new_value) for row in AuditLog.objects.order_by("pk")]


@pytest.mark.parametrize("kind", ["department", "course", "subject"])
def test_switching_a_record_off_and_on_is_logged_once(office, admin, subject, kind):
    record = {"department": subject.course.department, "course": subject.course, "subject": subject}[kind]
    for status in ("Active", "Inactive", "Inactive", "Active"):  # a second tab can send the same again
        office.post(reverse(f"{kind}_status", args=[record.pk]), {"status": status})
    noun = kind.title()
    assert logged() == [
        (f"{noun} deactivated", noun, {"status": "Active"}, {"status": "Inactive"}),
        (f"{noun} activated", noun, {"status": "Inactive"}, {"status": "Active"}),
    ]
    assert set(AuditLog.objects.values_list("user", "target_id")) == {(admin.pk, str(record.pk))}
    page = office.get(reverse("audit_log")).content.decode()
    assert f"{noun} deactivated" in page and str(record) in page.split("<tbody>")[1]


def test_new_maximum_and_pass_marks_are_logged(office, subject, details):
    url = reverse("subject_edit", args=[subject.pk])
    same = details["subject"] | {"subject_code": "CS301", "subject_name": "Data Structures"}
    office.post(url, same | {"credits": "4"})  # nothing about marks
    assert logged() == []
    office.post(url, same | {"maximum_marks": "80", "pass_marks": "32"})
    office.post(url, same | {"maximum_marks": "80", "pass_marks": "35"})
    assert logged() == [
        ("Subject marks changed", "Subject", {"maximum_marks": 100, "pass_marks": 40}, {"maximum_marks": 80, "pass_marks": 32}),
        ("Subject marks changed", "Subject", {"pass_marks": 32}, {"pass_marks": 35}),
    ]
    text = office.get(reverse("audit_log")).content.decode()
    assert "Maximum marks:" in text and "Pass marks:" in text and "CS301 Data Structures" in text


def test_a_refused_change_is_not_logged(office, subject, details):
    office.post(reverse("subject_edit", args=[subject.pk]), details["subject"] | {"maximum_marks": "20"})
    assert logged() == []
