import pytest
from django.contrib.auth.hashers import identify_hasher
from django.core.management import call_command
from django.urls import reverse

from accounts.models import User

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
