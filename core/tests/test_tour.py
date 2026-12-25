"""The guided tour: only in demo mode, only for the Admin, and it only reads."""
import json
import re

import pytest
from django.template.loader import render_to_string
from django.urls import resolve, reverse

from core.navigation import ADMIN_PAGES
from core.tour import STEPS, tour_steps

from .snapshot import every_row

pytestmark = pytest.mark.django_db


@pytest.fixture(autouse=True)
def demo(settings, tmp_path):
    settings.DEMO_MODE, settings.PRIVATE_DIR = True, tmp_path


def steps_on(html):
    found = re.search(r'<script id="tour-steps" type="application/json">(.*?)</script>', html, re.DOTALL)
    return json.loads(found[1]) if found else None


def test_the_admin_gets_the_button_and_the_steps_in_demo_mode(client, admin):
    client.force_login(admin)
    html = client.get(reverse("admin_dashboard")).content.decode()
    assert "Start tour" in html and "js/tour.js" in html
    assert steps_on(html) == tour_steps()


def test_without_demo_mode_nothing_of_the_tour_is_on_a_page(client, admin, settings):
    settings.DEMO_MODE = False
    client.force_login(admin)
    for _, name, _ in ADMIN_PAGES:
        assert "tour" not in client.get(reverse(name)).content.decode().lower(), name


def test_a_student_or_visitor_never_gets_it(client, student):
    assert "tour" not in client.get(reverse("login")).content.decode().lower()
    client.force_login(student.user)
    assert "tour" not in client.get(reverse("student_dashboard")).content.decode().lower()


def test_every_menu_page_is_on_the_tour():
    assert {name for _, name, _ in ADMIN_PAGES} <= {step.url_name for step in STEPS}


def test_a_page_is_visited_once():
    """Steps on the same page follow each other, or the tour would load it twice."""
    pages = [step.url_name for step in STEPS]
    assert len(set(pages)) == sum(1 for one, two in zip([None, *pages], pages) if one != two)


def test_no_step_opens_the_camera():
    for step in tour_steps():
        assert resolve(step["url"]).url_name not in ("session_live", "face_register"), step


def test_opening_every_page_of_the_tour_changes_nothing(client, admin):
    client.force_login(admin)
    before = every_row()
    for url in dict.fromkeys(step["url"] for step in tour_steps()):
        response = client.get(url)
        assert response.status_code == 200, url
        assert "data-camera" not in response.content.decode(), url
    assert every_row() == before


@pytest.mark.parametrize("template", ["403.html", "403_csrf.html", "404.html", "500.html"])
def test_an_error_page_has_nothing_of_the_tour(admin, rf, template):
    """It has no Start tour button, so the script would stop with an error."""
    request = rf.get("/")
    request.user = admin
    html = render_to_string(template, request=request)
    assert "Go to the start page" in html or template == "403_csrf.html"
    assert "tour" not in html.lower()
