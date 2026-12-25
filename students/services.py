from typing import Any

from axes.utils import reset as clear_lockout
from django.db import transaction

from academics.models import Course
from accounts.models import User
from accounts.services import end_sessions, give_temporary_password
from core.models import AuditLog, Status
from core.services import record_audit, record_changes

from .models import Student

LOGIN_FIELDS = ("name", "email", "mobile")


@transaction.atomic
def create_student(
    *,
    roll_number: str,
    name: str,
    email: str,
    course: Course,
    semester: int,
    section: str,
    academic_year: str,
    admission_year: int,
    mobile: str = "",
) -> tuple[Student, str]:
    """Returns the student and the temporary password, which cannot be read again later."""
    user = User.objects.create_user(roll_number, email, name=name, mobile=mobile)
    temporary_password = give_temporary_password(user)
    student = Student(
        user=user,
        roll_number=roll_number,
        department=course.department,
        course=course,
        semester=semester,
        section=section,
        academic_year=academic_year,
        admission_year=admission_year,
    )
    student.full_clean()
    student.save()
    return student, temporary_password


@transaction.atomic
def update_student(student: Student, changes: dict[str, Any], *, by: User) -> None:
    """Keeps the login in step: the username is the roll number, and the department is the course's."""
    old = {"roll_number": student.roll_number, "course": student.course.course_name}
    for field, value in changes.items():
        setattr(student.user if field in LOGIN_FIELDS else student, field, value)
    student.user.username = student.roll_number
    student.department = student.course.department
    student.full_clean()
    student.user.save(update_fields=["username", *LOGIN_FIELDS])
    student.save()
    new = {"roll_number": student.roll_number, "course": student.course.course_name}
    record_changes(by, AuditLog.Action.STUDENT_CHANGED, student, old, new)


@transaction.atomic
def reset_password(student: Student, *, by: User) -> str:
    """Returns the new temporary password. Any open session ends, because it was tied to the old one."""
    temporary_password = give_temporary_password(student.user)
    clear_lockout(username=student.user.username)
    record_audit(by, AuditLog.Action.PASSWORD_RESET, student)
    return temporary_password


@transaction.atomic
def set_student_status(student: Student, *, active: bool, by: User) -> None:
    """The only place that changes either status, so the two can never disagree."""
    old_status = student.status
    student.status = Status.ACTIVE if active else Status.INACTIVE
    student.save(update_fields=["status"])
    student.user.is_active = active
    student.user.save(update_fields=["is_active"])
    if not active:
        end_sessions(student.user)
    record_audit(
        by,
        AuditLog.Action.STUDENT_ACTIVATED if active else AuditLog.Action.STUDENT_DEACTIVATED,
        student,
        old={"status": old_status},
        new={"status": student.status},
    )
