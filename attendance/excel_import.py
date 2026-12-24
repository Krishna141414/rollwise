import datetime
from collections import defaultdict
from typing import Any

from django.utils import timezone

from academics.models import Subject
from accounts.models import User
from core.excel import ExcelImport, ImportRow
from core.models import Status
from students.models import Student

from .models import Attendance, AttendanceSession

DATE_SHAPES = ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d", "%d/%m/%Y", "%d-%m-%Y")  # the first is a real Excel date
SHOWN_DATE = "%d/%m/%Y"


class AttendanceImport(ExcelImport):
    """The file has no section or time, so each mark goes to the student's own class on that date."""

    name = "Attendance"
    row_name = "attendance mark"
    columns = ("Roll Number", "Subject Code", "Date", "Attendance Status")
    name_columns = ("Roll Number", "Subject Code", "Date")
    unique = {
        ("student", "subject", "date"):
            "{student.roll_number} also has a mark for {subject.subject_code} on {date:%d/%m/%Y} in"
    }
    code_columns = ("Roll Number", "Subject Code")

    def prepare(self, rows: list[ImportRow]) -> None:
        dates = set()
        for row in rows:
            date = read_date(row.values["Date"])
            if date:
                dates.add(date)
                row.values["Date"] = date.strftime(SHOWN_DATE)  # so the Admin sees how it was read
        self.today = timezone.localdate()
        self.students = {
            student.roll_number: student
            for student in Student.objects.filter(
                roll_number__in={row.values["Roll Number"].upper() for row in rows}
            ).select_related("course")
        }
        self.subjects = {
            (subject.course_id, subject.subject_code.upper()): subject
            for subject in Subject.objects.filter(course__in={student.course_id for student in self.students.values()})
        }
        self.marked = set(
            Attendance.objects.filter(
                student__in=self.students.values(), session__session_date__in=dates
            ).values_list("student", "session__subject", "session__session_date")
        )
        self.sessions = {}
        open_first = AttendanceSession.objects.filter(session_date__in=dates).order_by("-status", "pk")
        for session in open_first:
            self.sessions.setdefault((session.subject_id, session.session_date, session.section), session)

    def check_row(self, values: dict[str, str]) -> tuple[dict[str, Any], list[str]]:
        student, student_problem = self.find_student(values["Roll Number"].upper())
        subject, subject_problem = self.find_subject(student, values["Subject Code"])
        date, date_problem = self.check_date(student, values["Date"])
        status, status_problem = check_status(values["Attendance Status"])
        reasons = [problem for problem in (student_problem, subject_problem, date_problem, status_problem) if problem]
        session = None
        if student and subject and date:
            session = self.sessions.get((subject.pk, date, student.section))
            if (student.pk, subject.pk, date) in self.marked:
                reasons.append(f"{student.roll_number} is already marked for {subject.subject_code} on {values['Date']}.")
            elif session and session.status == AttendanceSession.State.OPEN:
                reasons.append(
                    f"{subject.subject_code} for section {student.section} on {values['Date']} is still open. "
                    "Close that session first."
                )
        return {"student": student, "subject": subject, "date": date, "status": status, "session": session}, reasons

    def find_student(self, roll_number: str) -> tuple[Student | None, str]:
        if not roll_number:
            return None, ""
        student = self.students.get(roll_number)
        if not student:
            advice = " If it starts with zeros, format the column as Text." if roll_number.isdecimal() else ""
            return None, f"Roll number {roll_number} was not found.{advice}"
        if student.status == Status.INACTIVE:
            return None, f"{student.roll_number} is an inactive student."
        return student, ""

    def find_subject(self, student: Student | None, code: str) -> tuple[Subject | None, str]:
        if not student or not code:
            return None, ""  # the code alone is not enough, because two courses may use the same one
        subject = self.subjects.get((student.course_id, code.upper()))
        if not subject:
            return None, f"Subject {code} was not found in {student.course}."
        if subject.status == Status.INACTIVE:
            return None, f"Subject {subject.subject_code} is inactive."
        if subject.semester != student.semester:
            return None, (
                f"{subject.subject_code} is taught in semester {subject.semester}, "
                f"but {student.roll_number} is in semester {student.semester}."
            )
        return subject, ""

    def check_date(self, student: Student | None, text: str) -> tuple[datetime.date | None, str]:
        if not text:
            return None, ""
        date = read_date(text)
        if not date:
            return None, f"Date {text} can't be read. Write it like 17/12/2026, with the day first."
        if date > self.today:
            return None, f"Date {text} is in the future."
        if student and date.year < student.admission_year:
            return None, f"Date {text} is before {student.roll_number} joined in {student.admission_year}."
        return date, ""

    def save(self, rows: list[ImportRow], by: User) -> None:
        classes = defaultdict(list)
        for row in rows:
            classes[row.data["subject"], row.data["date"], row.data["student"].section].append(row.data)
        marks = []
        for (subject, date, section), members in classes.items():
            session = members[0]["session"] or AttendanceSession.objects.create(
                subject=subject, semester=subject.semester, section=section, session_date=date,
                status=AttendanceSession.State.CLOSED, source=AttendanceSession.Source.EXCEL,
                require_liveness=False, created_by=by,
            )
            marks += [
                Attendance(
                    session=session, student=data["student"], attendance_status=data["status"],
                    recognition_method=Attendance.Method.EXCEL,
                )
                for data in members
            ]
        Attendance.objects.bulk_create(marks)


def read_date(text: str) -> datetime.date | None:
    for shape in DATE_SHAPES:
        try:
            return datetime.datetime.strptime(text, shape).date()
        except ValueError:
            continue
    return None


def check_status(text: str) -> tuple[str, str]:
    status = text.capitalize()
    if not text or status in Attendance.Mark.values:
        return status, ""
    return "", f"Attendance Status is {text}. Write Present or Absent."
