"""Percentages for the attendance pages. A class counts once its session is closed, and only for
students who have a mark in it, so nobody is marked down for classes before they joined."""
import datetime
from collections.abc import Iterable
from dataclasses import dataclass

from django.conf import settings
from django.db.models import Count, F, Q
from django.utils import timezone

from academics.models import Subject
from core.models import Status
from students.models import Student

from .models import Attendance, AttendanceSession
from .services import classes_needed

PRESENT = Q(attendance_status=Attendance.Mark.PRESENT)
CLOSED = Q(session__status=AttendanceSession.State.CLOSED)
# The same two for queries that start at the student or the session.
HAS_PRESENT = Q(attendance__attendance_status=Attendance.Mark.PRESENT)
HAS_CLOSED = Q(attendance__session__status=AttendanceSession.State.CLOSED)


@dataclass(frozen=True)
class Tally:
    attended: int
    conducted: int

    @property
    def percent(self) -> float | None:
        """Cut to one decimal, never rounded up, so 74.96 can't look like 75. None before the first class."""
        return (1000 * self.attended // self.conducted) / 10 if self.conducted else None

    @property
    def is_low(self) -> bool:
        return 100 * self.attended < settings.LOW_ATTENDANCE_PERCENT * self.conducted

    @property
    def classes_needed(self) -> int | None:
        return classes_needed(self.attended, self.conducted, settings.LOW_ATTENDANCE_PERCENT)


def add_tallies(rows: Iterable) -> list:
    """For records that were loaded with an attended and a conducted count."""
    rows = list(rows)
    for row in rows:
        row.tally = Tally(row.attended, row.conducted)
    return rows


# ---------- One student ----------


def current_marks(student: Student):
    """The marks that count towards the percentage: this semester of the student's course."""
    return Attendance.objects.filter(
        CLOSED, student=student, session__semester=student.semester, session__subject__course=student.course_id
    )


def overall_tally(student: Student) -> Tally:
    return Tally(**current_marks(student).aggregate(attended=Count("pk", filter=PRESENT), conducted=Count("pk")))


def subject_tallies(student: Student) -> list[tuple[Subject, Tally]]:
    """Every subject of the semester. An inactive one only shows when it has marks."""
    counts = {
        row["session__subject"]: Tally(row["attended"], row["conducted"])
        for row in current_marks(student).values("session__subject").annotate(
            attended=Count("pk", filter=PRESENT), conducted=Count("pk")
        )
    }
    subjects = Subject.objects.filter(
        Q(status=Status.ACTIVE) | Q(pk__in=counts), course=student.course_id, semester=student.semester
    ).order_by("subject_code")
    return [(subject, counts.get(subject.pk, Tally(0, 0))) for subject in subjects]


# ---------- Lists for the office ----------


def with_tallies(students, classes: Q = Q()):
    """Active students with the counts of their current semester. `classes` narrows the classes down, such as by date."""
    counts = classes & HAS_CLOSED & Q(
        attendance__session__semester=F("semester"), attendance__session__subject__course=F("course")
    )
    return students.filter(status=Status.ACTIVE).annotate(
        attended=Count("attendance", filter=counts & HAS_PRESENT),
        conducted=Count("attendance", filter=counts),
    )


def low_attendance(students=None) -> list[Student]:
    """Active students below the limit in their current semester, the lowest first."""
    students = Student.objects.all() if students is None else students
    return add_tallies(
        with_tallies(students)
        .alias(distance=100 * F("attended") - settings.LOW_ATTENDANCE_PERCENT * F("conducted"))
        .filter(conducted__gt=0, distance__lt=0)
        .select_related("user", "course")
        .order_by(1.0 * F("attended") / F("conducted"), "roll_number")
    )


def sessions_on(day) -> list[AttendanceSession]:
    return add_tallies(
        AttendanceSession.objects.filter(session_date=day)
        .select_related("subject__course")
        .annotate(attended=Count("attendance", filter=HAS_PRESENT), conducted=Count("attendance"))
        .order_by("subject__course__course_name", "semester", "section", "start_time", "subject__subject_code", "pk")
    )


@dataclass(frozen=True)
class Day:
    """One day with its sessions. Only the closed ones are in the total."""

    date: datetime.date
    sessions: list[AttendanceSession]
    closed: int
    total: Tally

    @property
    def open(self) -> int:
        return len(self.sessions) - self.closed

    @property
    def absent(self) -> int:
        return self.total.conducted - self.total.attended

    @property
    def is_today(self) -> bool:
        return self.date == timezone.localdate()


def summarise_day(day: datetime.date) -> Day:
    sessions = sessions_on(day)
    closed = [session.tally for session in sessions if session.status == AttendanceSession.State.CLOSED]
    total = Tally(sum(tally.attended for tally in closed), sum(tally.conducted for tally in closed))
    return Day(day, sessions, len(closed), total)


def last_day_with_sessions(until: datetime.date) -> datetime.date | None:
    days = AttendanceSession.objects.filter(session_date__lte=until).order_by("-session_date")
    return days.values_list("session_date", flat=True).first()


@dataclass(frozen=True)
class DayTally:
    date: datetime.date
    tally: Tally


def recent_days(until: datetime.date, limit: int) -> list[DayTally]:
    """The last days that had a closed session, the oldest first."""
    closed = AttendanceSession.objects.filter(status=AttendanceSession.State.CLOSED, session_date__lte=until)
    dates = list(closed.values_list("session_date", flat=True).distinct().order_by("-session_date")[:limit])
    if not dates:
        return []
    rows = (
        Attendance.objects.filter(CLOSED, session__session_date__range=(dates[-1], dates[0]))
        .values("session__session_date")
        .annotate(attended=Count("pk", filter=PRESENT), conducted=Count("pk"))
        .order_by("session__session_date")
    )
    return [DayTally(row["session__session_date"], Tally(row["attended"], row["conducted"])) for row in rows]


def class_marks():
    """Marks of active students, because a list of who is low is about students who are still here."""
    return Attendance.objects.filter(CLOSED, student__status=Status.ACTIVE)


def classes_of_subjects(subjects):
    """One row for each subject and section that has met."""
    return (
        class_marks().filter(session__subject__in=subjects)
        .values("session__subject", "session__section")
        .annotate(
            classes=Count("session", distinct=True), attended=Count("pk", filter=PRESENT), conducted=Count("pk")
        )
        .order_by(
            "session__subject__course__course_name", "session__semester", "session__subject__subject_code",
            "session__section",
        )
    )


def describe_classes(rows) -> list[dict]:
    """Adds the subject and the number of students below the limit to the rows of one page."""
    rows = list(rows)
    subjects = Subject.objects.select_related("course").in_bulk({row["session__subject"] for row in rows})
    low = {}
    by_student = (
        class_marks().filter(session__subject__in=subjects)
        .values("session__subject", "session__section", "student")
        .annotate(attended=Count("pk", filter=PRESENT), conducted=Count("pk"))
    )
    for row in by_student:
        key = row["session__subject"], row["session__section"]
        low[key] = low.get(key, 0) + Tally(row["attended"], row["conducted"]).is_low
    return [
        {
            "subject": subjects[row["session__subject"]], "section": row["session__section"],
            "classes": row["classes"], "tally": Tally(row["attended"], row["conducted"]),
            "low": low[row["session__subject"], row["session__section"]],
        }
        for row in rows
    ]


def students_in_class(subject: Subject, section: str) -> list[Student]:
    return add_tallies(
        Student.objects.filter(
            HAS_CLOSED, status=Status.ACTIVE,
            attendance__session__subject=subject, attendance__session__section=section,
        )
        .annotate(attended=Count("attendance", filter=HAS_PRESENT), conducted=Count("attendance"))
        .select_related("user")
        .order_by("roll_number")
    )
