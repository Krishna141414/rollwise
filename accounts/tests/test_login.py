import pytest
from django.contrib.auth.hashers import identify_hasher
from django.core.management import call_command
from django.urls import reverse

from accounts.models import User
from students.services import create_student

pytestmark = pytest.mark.django_db


def log_in(client, username, password):
    return client.post(reverse("login"), {"username": username, "password": password}, follow=True)


@pytest.mark.real_hasher
def test_createsuperuser_makes_an_admin(monkeypatch):
    monkeypatch.setenv("DJANGO_SUPERUSER_PASSWORD", "Right-pass-1")
    call_command("createsuperuser", interactive=False, username="head", email="head@example.com", name="Head")
    user = User.objects.get(username="head")
    assert user.user_type == User.Type.ADMIN
    assert identify_hasher(user.password).algorithm == "pbkdf2_sha256"


def test_admin_login_opens_the_admin_area(client, admin):
    response = log_in(client, "office", "Right-pass-1")
    assert response.redirect_chain[-1][0] == "/manage/"
    assert response.status_code == 200


def test_student_login_opens_the_student_area(client, student):
    student.user.set_password("Right-pass-2")
    student.user.save()
    response = log_in(client, "0012", "Right-pass-2")
    assert response.redirect_chain[-1][0] == "/me/"
    assert response.status_code == 200


def test_logout_ends_the_session(client, admin):
    client.force_login(admin)
    assert client.post(reverse("logout")).url == "/login/"
    assert client.get("/manage/").url == "/login/?next=/manage/"


def test_temporary_password_must_be_changed_first(client, new_student):
    student, temporary = new_student
    assert log_in(client, "0012", temporary).redirect_chain[-1][0] == "/password/"
    assert client.get("/me/").url == "/password/"

    fields = {"old_password": temporary, "new_password1": temporary, "new_password2": temporary}
    response = client.post(reverse("password_change"), fields)
    assert "different from the current one" in response.content.decode()
    assert client.get("/me/").url == "/password/"

    fields |= {"new_password1": "Blue-kettle-77", "new_password2": "Blue-kettle-77"}
    client.post(reverse("password_change"), fields)
    assert client.get("/me/").status_code == 200

    client.post(reverse("logout"))
    assert log_in(client, "0012", "Blue-kettle-77").redirect_chain[-1][0] == "/me/"


def test_five_wrong_logins_lock_only_that_username(client, admin, new_student):
    _, temporary = new_student
    for _ in range(5):
        response = log_in(client, "office", "wrong")
    assert response.status_code == 429
    assert "15 minutes" in response.content.decode()
    assert log_in(client, "office", "Right-pass-1").status_code == 429
    assert log_in(client, "0012", temporary).status_code == 200


def test_login_messages_are_plain(client, admin):
    assert "Wrong username or password." in log_in(client, "office", "wrong").content.decode()
    empty = log_in(client, "", "").content.decode()
    assert "Enter your username." in empty and "Enter your password." in empty


@pytest.mark.parametrize(
    ("fields", "message"),
    [
        ({"old_password": "wrong"}, "This is not your current password."),
        ({"old_password": ""}, "Enter your current password."),
        ({"new_password1": ""}, "Enter a new password."),
        ({"new_password2": ""}, "Repeat the new password."),
        ({"new_password2": "Blue-kettle-78"}, "The new passwords are not the same."),
        ({"new_password1": "Kt-7", "new_password2": "Kt-7"}, "Use at least 8 characters."),
        ({"new_password1": "93758261", "new_password2": "93758261"}, "Add a letter."),
        ({"new_password1": "password1", "new_password2": "password1"}, "too easy to guess"),
        ({"new_password1": "Right-pass-9", "new_password2": "Right-pass-9"}, None),
    ],
)
def test_change_password_messages_are_plain(client, admin, fields, message):
    client.force_login(admin)
    valid = {"old_password": "Right-pass-1", "new_password1": "Blue-kettle-77", "new_password2": "Blue-kettle-77"}
    response = client.post(reverse("password_change"), valid | fields)
    if message is None:
        assert response.status_code == 302
    else:
        assert message in response.content.decode()


@pytest.mark.parametrize(
    ("password", "part"), [("registrar1", "username"), ("AnjaliRao1", "name")]
)
def test_change_password_rejects_a_password_like_the_user(client, admin, password, part):
    admin.username, admin.name = "registrar", "Anjali Rao"
    admin.save()
    client.force_login(admin)
    fields = {"old_password": "Right-pass-1", "new_password1": password, "new_password2": password}
    html = client.post(reverse("password_change"), fields).content.decode()
    assert f"too close to your {part}" in html
    assert 'id="id_new_password1_error"' in html and 'id="id_new_password2_error"' not in html


def test_change_password_labels_are_plain(client, admin):
    client.force_login(admin)
    html = client.get(reverse("password_change")).content.decode()
    for label in ("Current password", "New password", "Repeat new password"):
        assert f">{label}</label>" in html


def test_roll_number_works_in_any_letter_case(client, course):
    student, temporary = create_student(
        roll_number="CS25001", name="Asha Verma", email="asha@example.com", course=course, semester=3,
        section="A", academic_year="2026-27", admission_year=2025,
    )
    assert log_in(client, "cs25001", temporary).context["user"] == student.user


def test_wrong_logins_count_together_in_any_letter_case(client, course):
    create_student(
        roll_number="CS25001", name="Asha Verma", email="asha@example.com", course=course, semester=3,
        section="A", academic_year="2026-27", admission_year=2025,
    )
    for typed in ("cs25001", "CS25001", "Cs25001", "cS25001", "cs25001"):
        response = log_in(client, typed, "wrong")
    assert response.status_code == 429


def test_an_exact_username_wins_over_a_roll_number_in_capitals(client, admin, course):
    create_student(
        roll_number="OFFICE", name="Asha Verma", email="asha@example.com", course=course, semester=3,
        section="A", academic_year="2026-27", admission_year=2025,
    )
    assert log_in(client, "office", "Right-pass-1").context["user"] == admin


def test_login_page_says_who_helps_with_a_forgotten_password(client, db):
    assert "Forgot your password? Ask the college office." in client.get(reverse("login")).content.decode()
