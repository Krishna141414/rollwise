"""Turns audit rows into words. Only details with a label here are ever shown, so a password or face number that
is recorded by mistake stays out of the page."""
from collections.abc import Iterable
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation

from django import forms
from django.db.models import QuerySet
from django.utils.dateparse import parse_date

from academics.models import Course, Department, Subject
from accounts.models import User
from attendance.models import Attendance
from fees.models import FeePayment, FeeStructure, StudentFee
from papers.models import QuestionPaper
from results.models import ExamResult
from students.models import Student

from .models import AuditLog
from .money import rupees
from .reports import PeriodForm, day_text

LABELS = {
    "status": "Status", "roll_number": "Roll number", "maximum_marks": "Maximum marks", "pass_marks": "Pass marks",
    "method": "Marked by", "version": "Consent version", "samples": "Samples",
    "students": "Students", "course": "Course", "academic_year": "Academic year", "semester": "Semester",
    "fee_type": "Fee", "amount": "Amount", "due_date": "Due date", "concession": "Concession", "net": "Net fee",
    "due": "Due dates", "receipt": "Receipt", "mode": "Paid by", "exam": "Exam", "subject": "Subject", "marks": "Marks",
    "student": "Student", "internal": "Internal", "external": "External", "total": "Total", "grade": "Grade",
    "points": "Grade points", "credits": "Credits", "result": "Result", "rules": "Grade rules",
    "results": "Results changed", "file": "File", "added": "Rows saved", "left_out": "Rows left out",
}
# Known, and kept back on purpose, because both come from comparing faces.
HIDDEN = {"score", "looks_like"}
MONEY = {"amount", "concession", "net"}
DATES = {"due_date"}

TARGETS = {
    "Department": (Department.objects.all(), str),
    "Course": (Course.objects.select_related("department"), lambda course: f"{course}, {course.department}"),
    "Subject": (Subject.objects.all(), str),
    "Student": (Student.objects.select_related("user"), str),
    "StudentFee": (
        StudentFee.objects.select_related("student__user", "fee_structure__course"),
        lambda fee: f"{fee.student}, {fee.fee_structure.fee_type}",
    ),
    "FeePayment": (
        FeePayment.objects.select_related("student_fee__student__user"), lambda payment: str(payment.student_fee.student),
    ),
    "FeeStructure": (FeeStructure.objects.select_related("course"), str),
    "Attendance": (
        Attendance.objects.select_related("student__user", "session__subject"),
        lambda mark: f"{mark.student}, {mark.session.subject.subject_code} on {day_text(mark.session.session_date)}",
    ),
    "ExamResult": (
        ExamResult.objects.select_related("student__user", "subject"), lambda result: f"{result.student}, {result.subject}",
    ),
    "QuestionPaper": (QuestionPaper.objects.select_related("subject"), str),
}
NAMES = {"GradeRule": "Grade rules"}


class AuditFilterForm(PeriodForm):
    action = forms.ChoiceField(choices=[("", "All actions"), *AuditLog.Action.choices], required=False)
    user = forms.ModelChoiceField(
        User.objects.none(), label="Done by", empty_label="Everybody", required=False,
        error_messages={"invalid_choice": "Choose a person from the list."},
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["user"].queryset = User.objects.filter(
            pk__in=AuditLog.objects.order_by().values("user").distinct()
        ).order_by("name")


def find_rows(chosen: dict) -> QuerySet:
    lookups = {"date_from": "created_date__date__gte", "date_to": "created_date__date__lte", "action": "action", "user": "user"}
    return AuditLog.objects.filter(
        **{lookup: chosen[name] for name, lookup in lookups.items() if chosen.get(name)}
    ).select_related("user")


@dataclass(frozen=True)
class Detail:
    label: str
    old: str  # empty when there was nothing before, or when it is the same
    new: str


def explain(rows: Iterable[AuditLog]) -> list[AuditLog]:
    """Adds what each row is about and what changed. One query for each kind of record on the page."""
    rows = list(rows)
    targets = {}
    for kind, (records, name) in TARGETS.items():
        ids = {int(row.target_id) for row in rows if row.target_type == kind and row.target_id}
        targets[kind] = {str(pk): name(record) for pk, record in records.in_bulk(ids).items()} if ids else {}
    for row in rows:
        row.about = targets.get(row.target_type, {}).get(row.target_id) or NAMES.get(row.target_type, "")
        if not row.about and not row.target_id:
            row.about = row.target_type  # an Excel import names its kind of file
        row.details, row.has_hidden = describe(row.old_value or {}, row.new_value or {})
    return rows


def describe(old: dict, new: dict) -> tuple[list[Detail], bool]:
    details, keys = [], old.keys() | new.keys()
    for key in (key for key in LABELS if key in keys):
        before, after = (as_words(key, values[key]) if key in values else "" for values in (old, new))
        if before != after:
            details.append(Detail(LABELS[key], before, after))
        elif key in ("student", "subject"):  # says which record it is, even when the record is gone
            details.append(Detail(LABELS[key], "", after))
    return details, bool(keys - LABELS.keys())


def as_words(key: str, value) -> str:
    if value is None:
        return "–"
    try:
        if key in MONEY:
            return rupees(Decimal(value))
        if key in DATES:
            return day_text(parse_date(value))
        if key == "due":
            return ", ".join(f"{rupees(Decimal(amount))} by {day_text(parse_date(day))}" for amount, day in value)
        if key == "rules":
            return ", ".join(f"{rule['grade']} from {rule['from']}% ({rule['points']} points)" for rule in value)
        if key == "results":
            return str(len(value))
    except (InvalidOperation, KeyError, TypeError, ValueError):
        pass  # written by an older version, so it is shown as it was saved
    return str(value)
