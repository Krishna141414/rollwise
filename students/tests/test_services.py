import pytest
from django.core.exceptions import ValidationError
from django.test import Client
from django.urls import reverse

from academics.models import Department
from accounts.models import User
from core.models import AuditLog
from students.models import Student
from students.services import create_student, reset_password, set_student_status, update_student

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


def test_reactivating_does_not_bring_an_old_login_back(client, student, admin):
    office = Client()
    office.force_login(admin)
    client.force_login(student.user)
    assert client.get("/me/").status_code == 200

    set_student_status(student, active=False, by=admin)
    set_student_status(student, active=True, by=admin)

    assert client.get("/me/").url == "/login/?next=/me/"
    assert office.get("/manage/").status_code == 200  # nobody else is logged out


def test_password_reset_gives_a_new_temporary_password(client, student, admin):
    student.user.set_password("Old-pass-77")
    student.user.save()

    temporary = reset_password(student, by=admin)

    user = User.objects.get(pk=student.user_id)
    assert user.check_password(temporary) and not user.check_password("Old-pass-77")
    client.post(reverse("login"), {"username": "0012", "password": temporary})
    assert client.get("/me/").url == "/password/"


def test_password_reset_ends_open_sessions(client, student, admin):
    client.force_login(student.user)
    assert client.get("/me/").status_code == 200
    reset_password(student, by=admin)
    assert client.get("/me/").url == "/login/?next=/me/"


def test_password_reset_clears_only_that_lockout(client, student, admin):
    for username in ("0012", "office"):
        for _ in range(5):
            response = client.post(reverse("login"), {"username": username, "password": "wrong"})
        assert response.status_code == 429
    temporary = reset_password(student, by=admin)
    assert client.post(reverse("login"), {"username": "0012", "password": temporary}).status_code == 302
    client.logout()
    assert client.post(reverse("login"), {"username": "office", "password": "Right-pass-1"}).status_code == 429


def test_password_reset_is_audited_without_the_password(student, admin):
    temporary = reset_password(student, by=admin)
    row = AuditLog.objects.values().get()
    assert (row["user_id"], row["action"], row["target_id"]) == (admin.pk, "Password reset", str(student.pk))
    assert temporary not in str(row) and User.objects.get(pk=student.user_id).password not in str(row)


@pytest.mark.real_hasher
def test_temporary_password_gets_the_full_hash_at_first_login(client, new_student):
    student, temporary = new_student
    before = student.user.password
    client.post(reverse("login"), {"username": "0012", "password": temporary})
    after = User.objects.get(pk=student.user_id).password
    assert before.startswith("pbkdf2_sha256$20000$")
    assert int(after.split("$")[1]) >= 1_000_000


def test_changing_the_roll_number_changes_the_username(student, admin):
    update_student(student, {"roll_number": "CS25099", "name": "Asha V Verma"}, by=admin)
    saved = Student.objects.select_related("user").get()
    assert (saved.roll_number, saved.user.username, saved.user.name) == ("CS25099", "CS25099", "Asha V Verma")
    assert saved.section == "A"
