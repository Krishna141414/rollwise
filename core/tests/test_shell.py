import re

import pytest
from django.test import Client
from django.urls import NoReverseMatch, reverse

from core import views
from core.navigation import ADMIN_PAGES, STUDENT_PAGES, build_navigation

pytestmark = pytest.mark.django_db


def menu_labels(html):
    menu = html.split('<ul class="nav-list">')[1].split("</ul>")[0]
    return re.findall(r'<i class="bi [^"]*" aria-hidden="true"></i>([^<]+)<', menu)


def test_each_role_sees_its_own_menu(client, admin, student):
    client.force_login(admin)
    assert menu_labels(client.get("/manage/").content.decode()) == [label for label, *_ in ADMIN_PAGES]
    client.force_login(student.user)
    assert menu_labels(client.get("/me/").content.decode()) == [label for label, *_ in STUDENT_PAGES]


def test_only_the_open_page_is_marked_active(monkeypatch):
    urls = {"dashboard": "/manage/", "students": "/manage/students/"}
    monkeypatch.setattr("core.navigation.reverse", urls.__getitem__)
    pages = [("Dashboard", "dashboard", "x"), ("Students", "students", "x")]

    def active(path):
        return [item["label"] for item in build_navigation(pages, path) if item["active"]]

    assert active("/manage/") == ["Dashboard"]
    assert active("/manage/students/7/edit/") == ["Students"]
    assert active("/manage/audit-log/") == []
    assert active("/password/") == []


@pytest.mark.parametrize("page, first", [
    ("course_add", "department_add"), ("subject_add", "course_add"), ("student_add", "course_add"),
    ("fee_structure_add", "course_add"), ("fee_assign", "fee_structure_add"), ("question_add", "subject_add"),
    ("session_start", "subject_add"), ("session_start", "student_add"),
])
def test_a_form_in_an_empty_college_says_what_to_add_first(client, admin, page, first):
    client.force_login(admin)
    html = client.get(reverse(page)).content.decode()
    form = html.split("<main")[1]
    assert f'yet. <a href="{reverse(first)}">Add ' in form


def test_a_form_with_something_to_choose_has_no_such_hint(client, admin, course):
    client.force_login(admin)
    assert "yet. <a" not in client.get(reverse("student_add")).content.decode()


def test_a_wrong_page_name_in_the_menu_is_an_error():
    """Every page exists now, so a missing one is a mistake and must not be hidden."""
    with pytest.raises(NoReverseMatch):
        build_navigation([("Typo", "no_such_page", "x")], "/manage/")


def test_temporary_password_page_has_no_menu(client, new_student):
    student, _ = new_student
    client.force_login(student.user)
    html = client.get("/password/").content.decode()
    assert "temporary password" in html and "nav-list" not in html


def test_styleguide_only_exists_in_development(client, settings, admin):
    client.force_login(admin)
    settings.DEBUG = False
    assert client.get("/styleguide/").status_code == 404
    settings.DEBUG = True
    response = client.get("/styleguide/")
    assert response.status_code == 200
    ids = re.findall(r'\sid="([^"]+)"', response.content.decode())
    assert len(ids) == len(set(ids))


def test_own_error_pages(client, admin, settings, monkeypatch):
    client.force_login(admin)
    assert "Page not found" in client.get("/no-such-page/").content.decode()
    assert "You can&#x27;t open this page" in client.get("/me/").content.decode().replace("'", "&#x27;")

    def fail(*args, **kwargs):
        raise RuntimeError("broken page")

    monkeypatch.setattr(views.AdminDashboardView, "get", fail)
    client.raise_request_exception = False
    response = client.get("/manage/")
    assert response.status_code == 500
    assert "Something went wrong" in response.content.decode() and settings.BRAND_NAME in response.content.decode()


def test_expired_form_page(admin):
    client = Client(enforce_csrf_checks=True)
    response = client.post("/login/", {"username": "office", "password": "x"})
    assert response.status_code == 403
    assert "This form has expired" in response.content.decode()


def test_wrong_login_explains_itself(client, admin):
    html = client.post("/login/", {"username": "office", "password": "wrong"}).content.decode()
    assert 'role="alert"' in html and "settles" not in html
    assert 'value="office"' in html and 'value="wrong"' not in html
