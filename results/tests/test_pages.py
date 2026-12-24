import re
from decimal import Decimal

import pytest
from django.urls import reverse

from core.models import AuditLog
from results.models import ExamResult, GradeRule
from results.services import active_rules
from students.services import create_student

pytestmark = pytest.mark.django_db


@pytest.fixture
def office(client, admin, rules):
    client.force_login(admin)
    return client


@pytest.fixture
def classmate(course):
    return create_student(
        roll_number="0013", name="Ravi Rao", email="ravi@example.com", course=course, semester=3, section="A",
        academic_year="2026-27", admission_year=2025,
    )[0]


def text_of(response):
    """The words on the page, without tags and extra spaces."""
    body = re.sub(r"<(script|template)\b.*?</\1>", " ", response.content.decode(), flags=re.S)
    return " ".join(re.sub(r"<[^>]+>", " ", body).replace("&#x27;", "'").split())


# ---------- The Admin's lists ----------


def test_the_list_has_one_row_for_each_student_with_results(office, give, student, classmate, subject, add_subject):
    give(student, subject, "30", "35"), give(student, add_subject("CS101", semester=1), "5", "5")
    give(classmate, subject, "30", "50")

    def found(**filters):
        return [row.roll_number for row in office.get(reverse("results"), filters).context["page_obj"]]

    assert found() == ["0012", "0013"] and found(outcome="failed") == ["0012"] and found(outcome="passed") == ["0013"]
    assert found(q="ravi") == ["0013"] and found(semester=1) == [] and found(q="nobody") == []
    [asha, ravi] = office.get(reverse("results")).context["page_obj"]
    assert (asha.summary.passed, asha.summary.subjects, asha.summary.credits_earned, asha.summary.credits) == (1, 2, 4, 8)
    page = text_of(office.get(reverse("results")))
    assert "1 of 2" in page and "CS101" in page


def test_the_list_needs_the_same_queries_for_more_rows(office, give, student, classmate, subject, django_assert_max_num_queries):
    give(student, subject, "30", "35"), give(classmate, subject, "30", "50")
    with django_assert_max_num_queries(14):
        office.get(reverse("results"))


def test_one_student_by_semester_the_newest_first(office, give, student, subject, add_subject):
    give(student, add_subject("CS101", semester=1), "5", "5"), give(student, subject, "30", "35")
    page = office.get(reverse("result_student", args=[student.pk]))
    assert [part["semester"] for part in page.context["semesters"]] == [3, 1]
    assert "Asha Verma" in text_of(page) and "Fail" in text_of(page)
    assert text_of(office.get(reverse("student_detail", args=[student.pk]))).count("1 of 2 subjects passed") == 1


def test_a_student_without_results_has_a_page_too(office, student):
    assert "No results yet" in text_of(office.get(reverse("result_student", args=[student.pk])))
    assert "No results yet" in text_of(office.get(reverse("results")))
    assert "No results yet" in text_of(office.get(reverse("result_semesters")))


def test_a_semester_sheet_has_students_and_subjects(office, course, give, student, classmate, subject, add_subject):
    other = add_subject("CS302")
    give(student, subject, "30", "35"), give(classmate, subject, "5", "5"), give(classmate, other, "40", "45")
    give(student, add_subject("CS101", semester=1), "50", "45")
    page = office.get(reverse("result_semesters"), {"course": course.pk, "semester": 3})
    assert [entry.subject_code for entry in page.context["subjects"]] == ["CS301", "CS302"]
    rows = [(row.roll_number, [cell and cell.grade for cell in row.cells]) for row in page.context["page_obj"]]
    assert rows == [("0012", ["B", None]), ("0013", ["F", "A"])]
    assert [(entry.passed, entry.taken) for entry in page.context["subjects"]] == [(1, 2), (1, 1)]
    opened = office.get(reverse("result_semesters"))  # without a choice it opens where there are results
    assert (opened.context["course"], opened.context["semester"]) == (course, 3)
    assert office.get(reverse("result_semesters"), {"course": "x", "semester": "99"}).status_code == 200


# ---------- Changing one result ----------


def test_change_marks_with_a_reason(office, give, student, subject, admin):
    result = give(student, subject, "20", "15")
    url = reverse("result_edit", args=[result.pk])
    assert "35 of 100" in text_of(office.get(url))
    for data, message in (
        ({"internal_marks": "20", "external_marks": "60", "reason": ""}, "Enter the reason."),
        ({"internal_marks": "40", "external_marks": "60.01", "reason": "x"}, "add up to 100.01"),
        ({"internal_marks": "-1", "external_marks": "60", "reason": "x"}, "Enter 0 or more."),
        ({"internal_marks": "NaN", "external_marks": "60", "reason": "x"}, "Enter a number"),
        ({"internal_marks": "1.005", "external_marks": "60", "reason": "x"}, "2 decimal places"),
    ):
        response = office.post(url, data)
        assert response.status_code == 200 and message in text_of(response)
    response = office.post(url, {"internal_marks": "20", "external_marks": "60", "reason": "Rechecked"}, follow=True)
    assert "80 of 100, grade A, Pass" in text_of(response)
    result.refresh_from_db()
    assert result.grade == "A" and AuditLog.objects.get().reason == "Rechecked"


def test_a_pass_on_the_fail_grade_is_explained_in_the_form(office, give, student, subject):
    result = give(student, subject, "20", "45")
    type(subject).objects.update(pass_marks=30)
    response = office.post(
        reverse("result_edit", args=[result.pk]), {"internal_marks": "20", "external_marks": "15", "reason": "x"}
    )
    assert "35 of 100 is a pass in CS301" in text_of(response)
    result.refresh_from_db()
    assert result.total_marks == 65


# ---------- Grade rules ----------


def rules_form(*rows, **extra):
    data = {"form-TOTAL_FORMS": len(rows), "form-INITIAL_FORMS": 0, "form-MAX_NUM_FORMS": 15}
    for number, row in enumerate(rows):
        data |= {f"form-{number}-{name}": value for name, value in zip(("grade", "min_percent", "grade_points"), row)}
    return data | extra


SHORT = [("A", "60", "9"), ("D", "40", "5"), ("F", "0", "0")]


def test_the_page_says_the_rules_are_an_example(office):
    page = text_of(office.get(reverse("grade_rules")))
    assert "only an example" in page and "not an official university scale" in page


def test_changed_rules_ask_first_and_then_recalculate(office, give, student, subject):
    result, url = give(student, subject, "30", "35"), reverse("grade_rules")
    question = office.post(url, rules_form(*SHORT))
    assert "1 saved result changes" in text_of(question) and "0012" in text_of(question)
    result.refresh_from_db()
    assert result.grade == "B" and len(active_rules()) == 7 and not AuditLog.objects.exists()

    again = office.post(url, rules_form(*SHORT, confirm="1", seen="old"))
    assert "changed while this page was open" in text_of(again) and len(active_rules()) == 7

    done = office.post(url, rules_form(*SHORT, confirm="1", seen=question.context["seen"]), follow=True)
    assert "Grade rules saved. 1 result recalculated." in text_of(done)
    result.refresh_from_db()
    assert (result.grade, result.grade_points) == ("A", 9) and AuditLog.objects.count() == 1


def test_rules_that_change_no_result_are_saved_at_once(office, give, student, subject):
    give(student, subject, "45", "50")
    rows = [(rule.grade, rule.min_percent, rule.grade_points) for rule in active_rules()]
    done = office.post(reverse("grade_rules"), rules_form(*rows, ("e", "30", "4.5")), follow=True)
    assert "No saved result changed." in text_of(done)
    assert GradeRule.objects.get(grade="E").grade_points == Decimal("4.5")


@pytest.mark.parametrize(
    ("rows", "message"),
    [
        ([("A", "60", "9"), ("D", "40", "5")], "One grade has to start at 0%"),
        ([("A", "60", "9"), ("F", "0", "0"), ("E", "0", "0")], "Two grades start at 0%"),
        ([("A", "60", "9"), ("B", "60.00", "8"), ("F", "0", "0")], "Two grades start at 60%"),
        ([("A", "60", "9"), ("a ", "50", "8"), ("F", "0", "0")], "A is there twice"),
        ([("F", "0", "0")], "at least one grade to pass with"),
        ([("A", "60", "9"), ("F", "0", "2")], "has 0 points"),
        ([("A", "101", "9"), ("F", "0", "0")], "Enter 100 or less."),
        ([("A", "-1", "9"), ("F", "0", "0")], "Enter 0 or more."),
        ([("A", "NaN", "9"), ("F", "0", "0")], "Enter a number"),
        ([("A", "60", ""), ("F", "0", "0")], "Enter the grade points."),
        ([("", "60", "9"), ("F", "0", "0")], "Enter the grade."),
        ([("A", "", "9"), ("F", "0", "0")], "Enter where the grade starts."),
    ],
)
def test_rules_that_make_no_sense_are_explained(office, rows, message):
    response = office.post(reverse("grade_rules"), rules_form(*rows))
    assert response.status_code == 200 and message in text_of(response)
    assert len(active_rules()) == 7 and not AuditLog.objects.exists()


def test_rules_that_cannot_grade_a_saved_pass_are_refused(office, give, student, subject):
    give(student, subject, "20", "25")
    response = office.post(reverse("grade_rules"), rules_form(("A", "50", "9"), ("F", "0", "0")))
    assert "45 of 100 is a pass in CS301" in text_of(response) and len(active_rules()) == 7


# ---------- A subject that has results ----------


def subject_form(subject, **changes):
    names = ("course", "semester", "subject_code", "subject_name", "credits", "maximum_marks", "pass_marks")
    return {name: getattr(subject, "course_id" if name == "course" else name) for name in names} | changes


def test_a_subject_cannot_get_less_marks_than_a_student_has(office, give, student, subject):
    give(student, subject, "30", "35.5")
    response = office.post(reverse("subject_edit", args=[subject.pk]), subject_form(subject, maximum_marks=65))
    assert "A student has 65.5 marks. Enter 66 or more." in text_of(response)
    office.post(reverse("subject_edit", args=[subject.pk]), subject_form(subject, maximum_marks=66))
    subject.refresh_from_db()
    assert subject.maximum_marks == 66


def test_new_pass_marks_leave_saved_results_alone_and_say_so(office, give, student, subject):
    result = give(student, subject, "20", "25")
    response = office.post(reverse("subject_edit", args=[subject.pk]), subject_form(subject, pass_marks=50), follow=True)
    assert "Saved results still use the old values" in text_of(response)
    result.refresh_from_db()
    assert result.result == "Pass"
    page = office.get(reverse("grade_rules"))
    assert "1 saved result no longer matches" in text_of(page)
    rows = [(rule.grade, rule.min_percent, rule.grade_points) for rule in active_rules()]
    seen = office.post(reverse("grade_rules"), rules_form(*rows)).context["seen"]
    office.post(reverse("grade_rules"), rules_form(*rows, confirm="1", seen=seen))
    result.refresh_from_db()
    assert result.result == "Fail" and "no longer matches" not in text_of(office.get(reverse("grade_rules")))


# ---------- The student's own page ----------


def test_students_see_only_their_own_results(client, give, student, classmate, subject, add_subject):
    give(student, subject, "30", "35.5"), give(student, add_subject("CS101", semester=1), "5", "5")
    give(classmate, subject, "11.11", "77.77")
    client.force_login(student.user)
    page = client.get(reverse("my_results"), {"student": classmate.pk})
    assert [(part["semester"], len(part["results"])) for part in page.context["semesters"]] == [(3, 1), (1, 1)]
    words = text_of(page)
    for part in ("65.5", "30", "35.5", "Grade", "B", "Credits", "Pass", "Fail", "Semester 3", "Semester 1", "CS301"):
        assert part in words
    assert "88.88" not in words and "Ravi" not in words


def test_students_cannot_change_results(client, give, student, subject):
    result = give(student, subject, "10", "10")
    client.force_login(student.user)
    marks = {"internal_marks": "50", "external_marks": "50", "reason": "x", "internal": "50", "external": "50"}
    assert client.post(reverse("my_results"), marks).status_code == 405
    for name, args in (
        ("result_edit", [result.pk]), ("grade_rules", []), ("result_import", []), ("results", []),
        ("result_student", [student.pk]), ("result_semesters", []), ("result_template", []),
    ):
        assert client.post(reverse(name, args=args), marks | {"action": "import"}).status_code == 403, name
    assert ExamResult.objects.get().total_marks == 20 and GradeRule.objects.count() == 7


def test_a_student_without_results_sees_why(client, student):
    client.force_login(student.user)
    assert "No results yet" in text_of(client.get(reverse("my_results")))
