import pytest
from django.core.exceptions import ValidationError
from django.urls import reverse

from academics.models import Department
from accounts.models import User
from core.models import AuditLog
from students.models import Student
from students.services import create_student, set_student_status

pytestmark = pytest.mark.django_db


def test_new_student_logs_in_with_roll_number_and_temporary_password(new_student):
    student, temporary = new_student
    assert student.user.username == "0012"
    assert student.user.user_type == User.Type.STUDENT
    assert student.user.must_change_password
    assert student.user.check_password(temporary)


def test_semester_must_exist_in_the_course_and_nothing_is_saved(course):
    with pytest.raises(ValidationError, match="only 8 semesters"):
        create_student(
            roll_number="0099", name="Ravi Rao", email="ravi@example.com", course=course, semester=9,
            section="A", academic_year="2026-27", admission_year=2025,
        )
    assert not User.objects.filter(username="0099").exists()


def test_department_must_match_the_course(student):
    student.department = Department.objects.create(department_name="Commerce")
    with pytest.raises(ValidationError, match="does not belong"):
        student.full_clean()


def test_deactivating_changes_both_statuses_and_ends_an_open_session(client, student, admin):
    client.force_login(student.user)
    assert client.get("/me/").status_code == 200

    set_student_status(student, active=False, by=admin)

    saved = Student.objects.select_related("user").get()
    assert (saved.status, saved.user.is_active) == ("Inactive", False)
    assert client.get("/me/").url == "/login/?next=/me/"
    row = AuditLog.objects.get()
    assert (row.user, row.action, row.target_id) == (admin, "Student deactivated", str(student.pk))


def test_deactivated_student_cannot_log_in(client, new_student, admin):
    student, temporary = new_student
    set_student_status(student, active=False, by=admin)
    response = client.post(reverse("login"), {"username": "0012", "password": temporary})
    assert response.status_code == 200
    assert "_auth_user_id" not in client.session


def test_reactivated_student_can_log_in_again(client, new_student, admin):
    student, temporary = new_student
    set_student_status(student, active=False, by=admin)
    set_student_status(student, active=True, by=admin)
    client.post(reverse("login"), {"username": "0012", "password": temporary})
    assert "_auth_user_id" in client.session
