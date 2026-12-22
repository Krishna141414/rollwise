import pytest

from academics.models import Course, Department, Subject
from accounts.models import User
from students.services import create_student


@pytest.fixture(autouse=True)
def fast_passwords(request, settings):
    """Real hashing is slow on purpose. Tests marked real_hasher keep the one the app uses."""
    if not request.node.get_closest_marker("real_hasher"):
        # The second one reads temporary passwords, which are quick already.
        settings.PASSWORD_HASHERS = [
            "django.contrib.auth.hashers.MD5PasswordHasher",
            "django.contrib.auth.hashers.PBKDF2PasswordHasher",
        ]


@pytest.fixture
def admin(db):
    return User.objects.create_superuser("office", "office@example.com", "Right-pass-1", name="Office Admin")


@pytest.fixture
def course(db):
    department = Department.objects.create(department_name="Computer Science")
    return Course.objects.create(department=department, course_name="B.Tech CSE", duration=4, total_semesters=8)


@pytest.fixture
def subject(course):
    return Subject.objects.create(
        course=course, semester=3, subject_code="CS301", subject_name="Data Structures", credits=4
    )


@pytest.fixture
def new_student(course):
    """A student exactly as the Admin creates one, with the temporary password."""
    return create_student(
        roll_number="0012", name="Asha Verma", email="asha@example.com", course=course, semester=3,
        section="A", academic_year="2026-27", admission_year=2025,
    )


@pytest.fixture
def student(new_student):
    student, _ = new_student
    student.user.must_change_password = False
    student.user.save()
    return student
