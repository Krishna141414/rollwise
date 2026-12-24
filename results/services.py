"""The rules around marks: total, grade, credits, pass or fail, and what happens to saved results when a rule changes."""
import hashlib
import json
from collections.abc import Iterable
from dataclasses import asdict, dataclass
from decimal import ROUND_DOWN, Decimal
from itertools import groupby

from django.db import transaction
from django.db.models import Count, Q

from academics.models import Subject
from accounts.models import User
from core.models import AuditLog, Status
from core.services import record_audit
from students.models import Student

from .models import ExamResult, GradeRule

ZERO = Decimal(0)
TENTH, HUNDREDTH = Decimal("0.1"), Decimal("0.01")


class ResultError(Exception):
    """The message is safe to show."""


@dataclass(frozen=True)
class Grading:
    """Everything that is worked out from the marks. The names are the fields of ExamResult."""

    total_marks: Decimal
    grade: str
    grade_points: Decimal
    credits_earned: Decimal
    result: str


@dataclass
class Saved:
    added: int = 0
    changed: int = 0
    same: int = 0


# ---------- Working out one result ----------


def active_rules() -> list[GradeRule]:
    return list(GradeRule.objects.filter(status=Status.ACTIVE).order_by("-min_percent"))


def grade_marks(subject: Subject, internal: Decimal, external: Decimal, rules: list[GradeRule]) -> Grading:
    """Pass or fail comes from the pass marks, and the grade from the percentage. If the two disagree, it stops."""
    total = internal + external
    failed_with = next((rule for rule in rules if rule.min_percent == 0), None)
    if total < subject.pass_marks:
        if not failed_with:
            raise ResultError("The grade rules have no fail grade. Add a grade that starts at 0%.")
        return Grading(total, failed_with.grade, ZERO, ZERO, ExamResult.Outcome.FAIL)

    # Multiplied instead of divided, so no mark is ever rounded up to the next grade.
    reached = [rule for rule in rules if total * 100 >= rule.min_percent * subject.maximum_marks]
    if not reached:
        raise ResultError(
            f"No grade rule covers {percent_text(total, subject.maximum_marks)}. Add one on the grade rules page."
        )
    rule = max(reached, key=lambda rule: rule.min_percent)
    if rule is failed_with:
        raise ResultError(
            f"{number_text(total)} of {subject.maximum_marks} is a pass in {subject.subject_code}, but the grade rules "
            f"give it {rule.grade}, the fail grade. Change the grade rules or the pass marks of the subject."
        )
    return Grading(total, rule.grade, rule.grade_points, subject.credits, ExamResult.Outcome.PASS)


def marks_problem(subject: Subject, internal: Decimal, external: Decimal) -> str:
    if internal < 0 or external < 0:
        return "Marks can't be negative."
    if internal + external > subject.maximum_marks:
        return (
            f"Internal and external marks add up to {number_text(internal + external)}, "
            f"but {subject.subject_code} has {subject.maximum_marks} at most."
        )
    return ""


def number_text(number: Decimal) -> str:
    """62.50 is written as 62.5, and 40.00 as 40."""
    text = f"{number:f}"
    return text.rstrip("0").rstrip(".") if "." in text else text


def percent_of(total: Decimal, maximum: int, step: Decimal = HUNDREDTH) -> Decimal:
    """Cut to two decimals, or to `step`, and never rounded up."""
    return (total * 100 / maximum).quantize(step, ROUND_DOWN)


def percent_text(total: Decimal, maximum: int) -> str:
    return number_text(percent_of(total, maximum)) + "%"


# ---------- Saving marks ----------


@transaction.atomic
def save_results(
    entries: Iterable[tuple[Student, Subject, Decimal, Decimal]], *, by: User, reason: str = ""
) -> Saved:
    """Adds new results and changes the ones that exist. Only a change of saved marks is recorded one by one."""
    entries, rules, saved = list(entries), active_rules(), Saved()
    existing = {
        (result.student_id, result.subject_id): result
        for result in ExamResult.objects.select_for_update().filter(student__in={student for student, *_ in entries})
    }
    for student, subject, internal, external in entries:
        if problem := marks_problem(subject, internal, external):
            raise ResultError(problem)
        grading = grade_marks(subject, internal, external, rules)
        result = existing.get((student.pk, subject.pk))
        if result and not would_change(result, internal, external, grading):
            saved.same += 1
            continue
        old = describe(result, student, subject) if result else None
        result = result or ExamResult(student=student, subject=subject, semester=subject.semester)
        result.internal_marks, result.external_marks = internal, external
        put(grading, result)
        result.save()
        if old:
            saved.changed += 1
            new = describe(result, student, subject)
            record_audit(by, AuditLog.Action.MARKS_CHANGED, result, old=old, new=new, reason=reason)
        else:
            saved.added += 1
    return saved


def change_marks(result: ExamResult, internal: Decimal, external: Decimal, *, by: User, reason: str) -> Saved:
    return save_results([(result.student, result.subject, internal, external)], by=by, reason=reason)


def would_change(result: ExamResult, internal: Decimal, external: Decimal, grading: Grading) -> bool:
    return (result.internal_marks, result.external_marks) != (internal, external) or any(
        getattr(result, name) != value for name, value in asdict(grading).items()
    )


def put(grading: Grading, result: ExamResult) -> None:
    for name, value in asdict(grading).items():
        setattr(result, name, value)


def describe(result: ExamResult, student: Student, subject: Subject) -> dict[str, str]:
    marks = {"internal": result.internal_marks, "external": result.external_marks, "total": result.total_marks}
    return {
        "student": student.roll_number, "subject": subject.subject_code,
        **{name: f"{value:.2f}" for name, value in marks.items()},
        "grade": result.grade, "points": f"{result.grade_points:.2f}", "credits": f"{result.credits_earned:.1f}",
        "result": str(result.result),
    }


# ---------- Showing results ----------


@dataclass(frozen=True)
class Summary:
    """Added up in Python, because SQLite adds decimals as floats."""

    passed: int
    subjects: int
    credits_earned: Decimal
    credits: Decimal
    failed_codes: list[str]


def summarise(results: Iterable[ExamResult]) -> Summary:
    results = list(results)
    failed = sorted(result.subject.subject_code for result in results if result.result == ExamResult.Outcome.FAIL)
    return Summary(
        passed=len(results) - len(failed), subjects=len(results),
        credits_earned=sum((result.credits_earned for result in results), ZERO),
        credits=sum((result.subject.credits for result in results), ZERO), failed_codes=failed,
    )


def results_of(student: Student) -> list[ExamResult]:
    return list(student.results.select_related("subject").order_by("-semester", "subject__subject_code"))


def by_semester(results: list[ExamResult]) -> list[dict]:
    """Expects them in the order of results_of."""
    groups = [(semester, list(group)) for semester, group in groupby(results, key=lambda result: result.semester)]
    return [{"semester": semester, "results": group, "summary": summarise(group)} for semester, group in groups]


def outcomes_by_semester() -> list[dict]:
    """How many subject results are a pass or a fail. One student has several of them."""
    outcome = {
        name: Count("pk", filter=Q(result=result))
        for name, result in (("passed", ExamResult.Outcome.PASS), ("failed", ExamResult.Outcome.FAIL))
    }
    return list(ExamResult.objects.values("semester").annotate(**outcome).order_by("semester"))


# ---------- Changing the grade rules ----------


def changes_from(rules: list[GradeRule]) -> list[tuple[ExamResult, Grading]]:
    """The saved results that these rules would change. Stops when they can't grade one of them."""
    results = ExamResult.objects.select_related("student__user", "subject").order_by("student__roll_number", "subject__subject_code")
    changes = []
    for result in results:
        grading = grade_marks(result.subject, result.internal_marks, result.external_marks, rules)
        if would_change(result, result.internal_marks, result.external_marks, grading):
            changes.append((result, grading))
    return changes


def fingerprint(changes: list[tuple[ExamResult, Grading]]) -> str:
    """Goes into the confirm form, so nobody confirms other changes than the ones on their screen."""
    content = [
        [result.pk, *(number_text(marks) for marks in (result.internal_marks, result.external_marks, grading.total_marks)),
         result.grade, result.result, grading.grade, grading.result]
        for result, grading in changes
    ]
    return hashlib.sha256(json.dumps(content).encode()).hexdigest()


@transaction.atomic
def save_rules(rules: list[GradeRule], *, seen: str, by: User) -> int:
    """Makes these the active rules and works the saved results out again. Returns how many of them changed."""
    changes = changes_from(rules)
    if fingerprint(changes) != seen:
        raise ResultError("Saved results changed while this page was open. Look at the new list, then save again.")
    old = describe_rules(active_rules())
    GradeRule.objects.exclude(grade__in=[rule.grade for rule in rules]).update(status=Status.INACTIVE)
    for rule in rules:
        GradeRule.objects.update_or_create(grade=rule.grade, defaults={
            "min_percent": rule.min_percent, "grade_points": rule.grade_points, "status": Status.ACTIVE,
        })
    moved = [
        {"student": result.student.roll_number, "subject": result.subject.subject_code, "old": result.grade, "new": grading.grade}
        for result, grading in changes
    ]
    for result, grading in changes:
        put(grading, result)
    ExamResult.objects.bulk_update([result for result, _ in changes], list(Grading.__dataclass_fields__), batch_size=100)
    new = describe_rules(active_rules())
    if new != old or moved:
        record_audit(
            by, AuditLog.Action.GRADE_RULE_CHANGED, "GradeRule", old={"rules": old}, new={"rules": new, "results": moved}
        )
    return len(changes)


def describe_rules(rules: list[GradeRule]) -> list[dict[str, str]]:
    return [
        {"grade": rule.grade, "from": number_text(rule.min_percent), "points": number_text(rule.grade_points)}
        for rule in rules
    ]
