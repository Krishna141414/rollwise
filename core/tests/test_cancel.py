"""Cancel once sent the form, and a payment was recorded. These tests open every page, so no form can do it again."""
import pytest
from django.template import Context, Template
from django.test.html import Element, parse_html
from django.urls import get_resolver, reverse

from fees.models import FeePayment

pytestmark = pytest.mark.django_db


# These have an id but no page: they only take a POST, or they send a file.
NO_PAGE = {
    "department_status", "course_status", "subject_status", "student_status", "student_password", "session_picture",
    "session_mode", "session_mark", "session_close", "consent_give", "consent_withdraw", "face_sample", "face_save",
    "fee_receipt", "my_receipt", "question_status", "question_delete", "paper_regenerate", "paper_approve", "paper_pdf",
    "paper_delete",
}


def every_page(patterns):
    for entry in patterns:
        if hasattr(entry, "url_patterns"):
            yield from every_page(entry.url_patterns)
        elif entry.name not in NO_PAGE:
            yield entry.name, bool(entry.pattern.converters)


def elements(node):
    for child in node.children:
        if isinstance(child, Element):
            yield child
            yield from elements(child)


def words(node):
    return " ".join(child if isinstance(child, str) else words(child) for child in node.children).strip()


def forms_with_cancel(client, records):
    """Every Cancel inside a form, on every page that the logged-in person can open."""
    for name, needs_id in every_page(get_resolver().url_patterns):
        assert not needs_id or name in records, f"Add a record for {name}, or list it in NO_PAGE."
        url = reverse(name, args=records.get(name))
        response = client.get(url)
        if response.status_code != 200 or not response["Content-Type"].startswith("text/html"):
            continue
        for form in elements(parse_html(response.content.decode())):
            if form.name == "form":
                for element in elements(form):
                    if element.name in ("a", "button") and words(element) == "Cancel":
                        yield name, url, element.name, dict(element.attributes)


def test_cancel_never_sends_a_form(client, admin, records):
    client.force_login(admin)
    found = list(forms_with_cancel(client, records))
    for name, url, tag, attributes in found:
        if "data-bs-dismiss" in attributes:  # closes a question on the same page
            assert (tag, attributes["type"]) == ("button", "button"), name
            continue
        assert tag == "a" and attributes.get("href"), f"Cancel on {name} sends the form"
        assert attributes["href"] != url and client.get(attributes["href"]).status_code == 200, name
    assert {
        "fee_pay", "fee_terms", "fee_assign", "fee_structure_add", "fee_structure_edit", "student_add", "student_edit",
        "session_start", "department_add", "course_edit", "subject_add", "question_add", "question_edit",
        "paper_set", "paper_edit", "paper_detail", "result_edit", "grade_rules",
    } <= {name for name, *_ in found}
    assert not FeePayment.objects.exists()


def test_a_link_button_without_an_address_is_an_error():
    """Without it the button would silently become one that sends the form."""
    for words_in_template in ('href=missing', 'href=""', "href=nothing"):
        with pytest.raises(ValueError, match="Cancel"):
            Template('{% load ui %}{% button "Cancel" ' + words_in_template + " %}").render(Context({"nothing": None}))
    assert 'type="submit"' in Template('{% load ui %}{% button "Save" %}').render(Context())
