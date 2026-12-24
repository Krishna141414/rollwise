import re
from decimal import Decimal
from typing import Any

from academics.models import Subject
from accounts.models import User
from core.excel import ExcelImport, ImportRow
from students.models import Student

from .models import ExamResult
from .services import ResultError, Saved, active_rules, grade_marks, marks_problem, number_text, save_results, would_change

# Only plain digits. Decimal() itself also reads NaN, Infinity and 1e5.
NUMBER = re.compile(r"-?\d+(\.\d+)?", re.ASCII)


class ResultImport(ExcelImport):
    """Older semesters are welcome, and so are students and subjects that are inactive by now."""

    name = "Results"
    row_name = "result"
    columns = ("Roll Number", "Subject Code", "Semester", "Internal Marks", "External Marks")
    name_columns = ("Roll Number", "Subject Code")
    unique = {("student", "subject"): "{student.roll_number} also has marks for {subject.subject_code} in"}
    code_columns = ("Roll Number", "Subject Code")

    def __init__(self, update_existing: bool = False):
        self.update_existing = update_existing

    def prepare(self, rows: list[ImportRow]) -> None:
        self.students = {
            student.roll_number: student
            for student in Student.objects.filter(
                roll_number__in={row.values["Roll Number"].upper() for row in rows}
            ).select_related("course", "user")
        }
        self.subjects = {
            (subject.course_id, subject.subject_code.upper()): subject
            for subject in Subject.objects.filter(course__in={student.course_id for student in self.students.values()})
        }
        self.saved = {
            (result.student_id, result.subject_id): result
            for result in ExamResult.objects.filter(student__in=self.students.values())
        }
        self.rules = active_rules()

    def check_row(self, values: dict[str, str]) -> tuple[dict[str, Any], list[str]]:
        student, student_problem = self.find_student(values["Roll Number"].upper())
        subject, subject_problem = self.find_subject(student, values["Subject Code"])
        internal, internal_problem = read_marks("Internal Marks", values["Internal Marks"])
        external, external_problem = read_marks("External Marks", values["External Marks"])
        data = {"student": student, "subject": subject, "internal": internal, "external": external}
        reasons = [
            student_problem, subject_problem, check_semester(student, subject, values["Semester"]), internal_problem,
            external_problem,
        ]
        if subject and internal is not None and external is not None:
            reasons += self.check_result(data)
        return data, [reason for reason in reasons if reason]

    def check_result(self, data: dict[str, Any]) -> list[str]:
        student, subject, internal, external = (data[name] for name in ("student", "subject", "internal", "external"))
        if problem := marks_problem(subject, internal, external):
            return [problem]
        try:
            data["grading"] = grade_marks(subject, internal, external, self.rules)
        except ResultError as error:
            return [str(error)]
        result = data["result"] = self.saved.get((student.pk, subject.pk))
        if result and not self.update_existing:
            sums = " + ".join(number_text(marks) for marks in (result.internal_marks, result.external_marks))
            return [
                f"{student.roll_number} already has {sums} = {number_text(result.total_marks)} in {subject.subject_code}. "
                "Tick “Update existing marks” to change that."
            ]
        data["changes"] = bool(result) and would_change(result, internal, external, data["grading"])
        return []

    def find_student(self, roll_number: str) -> tuple[Student | None, str]:
        student = self.students.get(roll_number)
        if student or not roll_number:
            return student, ""
        advice = " If it starts with zeros, format the column as Text." if roll_number.isdecimal() else ""
        return None, f"Roll number {roll_number} was not found.{advice}"

    def find_subject(self, student: Student | None, code: str) -> tuple[Subject | None, str]:
        if not student or not code:
            return None, ""  # the code alone is not enough, because two courses may use the same one
        subject = self.subjects.get((student.course_id, code.upper()))
        return subject, "" if subject else f"Subject {code} was not found in {student.course}."

    def save(self, rows: list[ImportRow], by: User) -> Saved:
        entries = [tuple(row.data[name] for name in ("student", "subject", "internal", "external")) for row in rows]
        return save_results(entries, by=by, reason="Excel upload")


def read_marks(column: str, text: str) -> tuple[Decimal | None, str]:
    if not text:
        return None, ""
    if not NUMBER.fullmatch(text):
        return None, f"{column} is {text}. Write a number such as 25 or 25.5."
    marks = Decimal(text)
    if marks < 0:
        return None, f"{column} can't be negative."
    if marks != round(marks, 2):
        return None, f"{column} is {text}. Use at most 2 decimal places."
    return marks, ""


def check_semester(student: Student | None, subject: Subject | None, text: str) -> str:
    if not text:
        return ""
    if not re.fullmatch(r"\d+(\.0+)?", text, re.ASCII):
        return f"Semester is {text}. Write a number such as 3."
    if not subject:
        return ""
    semester = int(Decimal(text))
    if semester != subject.semester:
        return f"{subject.subject_code} is a subject of semester {subject.semester}, not {semester}."
    if semester > student.semester:
        return f"{subject.subject_code} is in semester {semester}, but {student.roll_number} is only in semester {student.semester}."
    return ""
