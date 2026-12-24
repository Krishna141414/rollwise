from decimal import Decimal

import pytest

from core.models import AuditLog
from results.models import ExamResult, GradeRule
from results.services import (
    ResultError, active_rules, change_marks, changes_from, fingerprint, grade_marks, marks_problem, save_results, save_rules,
)

pytestmark = pytest.mark.django_db

CENT = Decimal("0.01")
BOUNDARIES = [("A+", 90, 10), ("A", 80, 9), ("B+", 70, 8), ("B", 60, 7), ("C", 50, 6), ("D", 40, 5)]


def graded(subject, total, rules):
    """The marks are split over internal and external, so both count."""
    internal = min(Decimal(total), Decimal("12.34"))
    return grade_marks(subject, internal, Decimal(total) - internal, rules)


def rule(grade, percent, points):
    return GradeRule(grade=grade, min_percent=Decimal(percent), grade_points=Decimal(points))


# ---------- Total, grade, credits, pass or fail ----------


@pytest.mark.parametrize("maximum", [100, 75, 150])
@pytest.mark.parametrize(("grade", "percent", "points"), BOUNDARIES)
def test_each_boundary_exactly_below_and_above(add_subject, rules, maximum, grade, percent, points):
    subject = add_subject("X", maximum_marks=maximum, pass_marks=maximum * 40 // 100)
    boundary = Decimal(maximum * percent) / 100
    names = [name for name, *_ in BOUNDARIES] + ["F"]
    for total in (boundary, boundary + CENT):
        result = graded(subject, total, rules)
        assert (result.total_marks, result.grade, result.grade_points) == (total, grade, points)
        assert (result.result, result.credits_earned) == ("Pass", 4)
    below = graded(subject, boundary - CENT, rules)
    assert below.grade == names[names.index(grade) + 1]
    assert below.result == ("Fail" if grade == "D" else "Pass")


def test_nothing_is_rounded_up_to_a_boundary(add_subject, rules):
    subject = add_subject("X", maximum_marks=100, pass_marks=40)
    assert graded(subject, "39.99", rules).result == "Fail"
    assert graded(add_subject("Y", maximum_marks=1000, pass_marks=300), "899.99", rules).grade == "A"  # 89.999%


@pytest.mark.parametrize("total", ["39.99", "0", "39"])
def test_a_failed_subject_gets_nothing(add_subject, rules, total):
    result = graded(add_subject("X"), total, rules)
    assert (result.result, result.grade, result.grade_points, result.credits_earned) == ("Fail", "F", 0, 0)


def test_the_pass_marks_decide_and_not_the_percentage(add_subject, rules):
    strict = add_subject("X", maximum_marks=100, pass_marks=50)
    result = graded(strict, "49.99", rules)  # 49.99% would be a D
    assert (result.result, result.grade, result.grade_points, result.credits_earned) == ("Fail", "F", 0, 0)
    assert graded(strict, "50", rules).grade == "C"


def test_a_failed_subject_has_no_points_even_if_the_rule_has_some(add_subject):
    assert graded(add_subject("X"), "10", [rule("P", 40, 5), rule("F", 0, 3)]).grade_points == 0


def test_a_pass_that_would_get_the_fail_grade_stops(add_subject, rules):
    easy = add_subject("X", maximum_marks=100, pass_marks=35)
    with pytest.raises(ResultError, match=r"37 of 100 is a pass in X, but the grade rules give it F, the fail grade"):
        graded(easy, "37", rules)
    assert graded(easy, "34.99", rules).grade == "F" and graded(easy, "40", rules).grade == "D"


def test_a_percentage_without_a_rule_stops(add_subject):
    no_fail_grade = [rule("A", 80, 9), rule("D", 40, 5)]
    lenient = add_subject("X", pass_marks=30)
    with pytest.raises(ResultError, match="No grade rule covers 35%"):
        graded(lenient, "35", no_fail_grade)
    with pytest.raises(ResultError, match="no fail grade"):
        graded(lenient, "20", no_fail_grade)
    with pytest.raises(ResultError, match="no fail grade"):
        graded(lenient, "20", [])


def test_inactive_rules_are_not_used(rules):
    GradeRule.objects.filter(grade="A+").update(status="Inactive")
    assert [entry.grade for entry in active_rules()] == ["A", "B+", "B", "C", "D", "F"]


@pytest.mark.parametrize(
    ("internal", "external", "problem"),
    [("30", "70", ""), ("0", "0", ""), ("30", "70.01", "add up to 100.01"), ("-0.01", "50", "negative"), ("20", "-1", "negative")],
)
def test_marks_stay_between_zero_and_the_maximum(add_subject, internal, external, problem):
    found = marks_problem(add_subject("X"), Decimal(internal), Decimal(external))
    assert problem in found and bool(found) == bool(problem)


# ---------- Saving ----------


def test_a_result_is_saved_with_everything_worked_out(give, student, subject):
    result = give(student, subject, "22.5", "40")
    result.full_clean()
    assert (result.total_marks, result.grade, result.result, result.semester) == (Decimal("62.5"), "B", "Pass", 3)
    assert not AuditLog.objects.exists()  # the upload has its own row


def test_changed_marks_are_worked_out_again_and_recorded(give, student, subject, admin):
    result = give(student, subject, "10", "20")
    assert (result.result, result.credits_earned) == ("Fail", 0)
    change_marks(result, Decimal("10"), Decimal("45"), by=admin, reason="Supplementary exam")
    result.refresh_from_db()
    assert (result.total_marks, result.grade, result.result, result.credits_earned) == (55, "C", "Pass", 4)
    row = AuditLog.objects.get()
    assert (row.action, row.reason, row.target_id) == ("Marks changed", "Supplementary exam", str(result.pk))
    assert row.old_value == {
        "student": "0012", "subject": "CS301", "internal": "10.00", "external": "20.00", "total": "30.00",
        "grade": "F", "points": "0.00", "credits": "0.0", "result": "Fail",
    }
    assert (row.new_value["external"], row.new_value["grade"], row.new_value["result"]) == ("45.00", "C", "Pass")


def test_saving_tells_new_changed_and_equal_apart(give, student, subject, add_subject, admin):
    give(student, subject, "10", "20")
    other, third = add_subject("CS302"), add_subject("CS303")
    give(student, other, "20", "20")
    saved = save_results([
        (student, subject, Decimal("10"), Decimal("50")), (student, other, Decimal("20.00"), Decimal("20")),
        (student, third, Decimal("1"), Decimal("2")),
    ], by=admin)
    assert (saved.added, saved.changed, saved.same) == (1, 1, 1)
    assert AuditLog.objects.count() == 1 and ExamResult.objects.count() == 3


def test_the_same_marks_pick_up_new_credits(give, student, subject, admin):
    result = give(student, subject, "30", "35")
    subject.credits = Decimal("3")
    subject.save()
    assert save_results([(student, subject, Decimal("30"), Decimal("35"))], by=admin).changed == 1
    result.refresh_from_db()
    assert result.credits_earned == 3 and AuditLog.objects.get().new_value["credits"] == "3.0"


def test_wrong_marks_are_never_saved(give, student, subject, admin):
    result = give(student, subject, "10", "20")
    for internal, external in (("60", "41"), ("-1", "50")):
        with pytest.raises(ResultError):
            change_marks(result, Decimal(internal), Decimal(external), by=admin, reason="x")
    result.refresh_from_db()
    assert result.total_marks == 30 and not AuditLog.objects.exists()


# ---------- Changing the rules ----------


NEW = [rule("A", 60, 9), rule("D", 40, 5), rule("F", 0, 0)]


def test_new_rules_change_nothing_until_they_are_confirmed(give, student, subject, add_subject, admin):
    good, low = give(student, subject, "30", "35"), give(student, add_subject("CS302"), "5", "6")
    changes = changes_from(NEW)
    assert [(result.pk, result.grade, new.grade) for result, new in changes] == [(good.pk, "B", "A")]
    good.refresh_from_db()
    assert good.grade == "B" and len(active_rules()) == 7 and not AuditLog.objects.exists()

    assert save_rules(NEW, seen=fingerprint(changes), by=admin) == 1
    good.refresh_from_db(), low.refresh_from_db()
    assert (good.grade, good.grade_points, good.total_marks, low.grade) == ("A", 9, 65, "F")
    assert [entry.grade for entry in active_rules()] == ["A", "D", "F"]
    row = AuditLog.objects.get()
    assert row.action == "Grade rule changed" and len(row.old_value["rules"]) == 7 and len(row.new_value["rules"]) == 3
    assert row.new_value["results"] == [{"student": "0012", "subject": "CS301", "old": "B", "new": "A"}]


def test_rules_are_not_saved_when_other_results_would_change_now(give, student, subject, admin):
    seen = fingerprint(changes_from(NEW))
    give(student, subject, "30", "35")  # uploaded while the question was on the screen
    with pytest.raises(ResultError, match="changed while this page was open"):
        save_rules(NEW, seen=seen, by=admin)
    assert len(active_rules()) == 7 and not AuditLog.objects.exists()


def test_rules_that_cannot_grade_a_saved_result_are_refused(give, student, subject, admin):
    give(student, subject, "20", "25")
    for rules, message in (
        ([rule("A", 50, 9), rule("F", 0, 0)], "45 of 100 is a pass"),
        ([rule("A", 50, 9)], "No grade rule covers 45%"),
    ):
        with pytest.raises(ResultError, match=message):
            changes_from(rules)
        with pytest.raises(ResultError, match=message):
            save_rules(rules, seen="", by=admin)
    assert len(active_rules()) == 7


def test_a_removed_grade_comes_back_when_it_is_added_again(rules, admin):
    save_rules(NEW, seen=fingerprint([]), by=admin)
    save_rules([*NEW, rule("B", 50, "7.5")], seen=fingerprint([]), by=admin)
    assert [(entry.grade, entry.grade_points) for entry in active_rules()] == [("A", 9), ("B", Decimal("7.5")), ("D", 5), ("F", 0)]
    assert GradeRule.objects.count() == 7


def test_saving_the_same_rules_writes_no_audit_row(rules, admin):
    save_rules(active_rules(), seen=fingerprint([]), by=admin)
    assert not AuditLog.objects.exists()


def test_a_changed_subject_shows_up_as_results_to_recalculate(give, student, subject, admin):
    give(student, subject, "20", "25")
    assert changes_from(active_rules()) == []
    subject.pass_marks = 50
    subject.save()
    [(result, new)] = changes_from(active_rules())
    assert (result.result, new.result, new.credits_earned) == ("Pass", "Fail", 0)
