from django.db import transaction
from django.utils.crypto import get_random_string

from academics.models import Course
from accounts.models import User
from core.models import AuditLog, Status
from core.services import record_audit

from .models import Student

# No 0/O or 1/l/I, because the Admin reads this password out or writes it down.
PASSWORD_CHARACTERS = "abcdefghjkmnpqrstuvwxyzABCDEFGHJKLMNPQRSTUVWXYZ23456789"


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
    temporary_password = get_random_string(10, PASSWORD_CHARACTERS)
    user = User.objects.create_user(
        roll_number, email, temporary_password, name=name, mobile=mobile, must_change_password=True
    )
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
def set_student_status(student: Student, *, active: bool, by: User) -> None:
    """The only place that changes either status, so the two can never disagree."""
    old_status = student.status
    student.status = Status.ACTIVE if active else Status.INACTIVE
    student.save(update_fields=["status"])
    student.user.is_active = active
    student.user.save(update_fields=["is_active"])
    record_audit(
        by,
        AuditLog.Action.STUDENT_ACTIVATED if active else AuditLog.Action.STUDENT_DEACTIVATED,
        student,
        old={"status": old_status},
        new={"status": student.status},
    )
