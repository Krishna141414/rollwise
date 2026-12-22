import pytest
from django.urls import get_resolver
from django.urls.converters import IntConverter

pytestmark = pytest.mark.django_db


def urls_under(prefix):
    """Every URL in the project below a prefix, so a new page cannot be forgotten."""

    def walk(patterns, path, converters):
        for entry in patterns:
            route = path + str(entry.pattern)
            known = converters | entry.pattern.converters
            if hasattr(entry, "url_patterns"):
                yield from walk(entry.url_patterns, route, known)
            else:
                for name, converter in known.items():
                    value = "1" if isinstance(converter, IntConverter) else "x"
                    route = route.replace(f"<{type_name(converter)}:{name}>", value).replace(f"<{name}>", value)
                assert "<" not in route, f"Teach this test how to fill in {route}"
                yield "/" + route

    def type_name(converter):
        return type(converter).__name__.removesuffix("Converter").lower()

    found = [url for url in walk(get_resolver().url_patterns, "", {}) if url.startswith(prefix)]
    assert found
    return found


def test_student_gets_403_on_every_admin_url(client, student):
    client.force_login(student.user)
    assert {url: client.get(url).status_code for url in urls_under("/manage/")} == dict.fromkeys(
        urls_under("/manage/"), 403
    )


def test_admin_gets_403_on_every_student_url(client, admin):
    client.force_login(admin)
    assert {url: client.get(url).status_code for url in urls_under("/me/")} == dict.fromkeys(urls_under("/me/"), 403)


def test_logged_out_visitor_goes_to_login(client):
    for url in [*urls_under("/manage/"), *urls_under("/me/"), "/", "/password/"]:
        response = client.get(url)
        assert (response.status_code, response.url) == (302, f"/login/?next={url}")


def test_django_admin_site_is_not_mounted(client):
    assert client.get("/admin/").status_code == 404
