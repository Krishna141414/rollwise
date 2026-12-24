"""Who gets in where. Every list is made from the URL config, so a new page can't be forgotten."""
import datetime
from decimal import Decimal

import pytest
from django.contrib.sessions.models import Session
from django.test import Client
from django.urls import get_resolver, reverse

from attendance.models import AttendanceSession
from attendance.services import give_consent, mark_by_hand
from fees.services import assign_fee, record_payment
from results.services import save_results
from students.services import create_student

from .snapshot import every_row

pytestmark = pytest.mark.django_db

OPEN_TO_ALL = {"login"}
# The actions that belong to a page with an id, and the page to take the id from.
SAME_ID = {
    "department_status": "department_edit", "course_status": "course_edit", "subject_status": "subject_edit",
    "student_status": "student_edit", "student_password": "student_edit", "question_status": "question_edit",
    "question_delete": "question_edit", "paper_regenerate": "paper_edit", "paper_approve": "paper_edit",
    "paper_delete": "paper_edit", "paper_pdf": "paper_edit", "session_picture": "session_live",
    "session_mode": "session_live", "session_mark": "session_live", "session_close": "session_live",
    "consent_give": "face_register", "consent_withdraw": "face_register", "face_sample": "face_register",
    "face_save": "face_register",
}
ONLY_POST = {
    "logout", "department_status", "course_status", "subject_status", "student_status", "question_status",
    "question_delete", "paper_regenerate", "paper_approve", "paper_delete", "session_picture", "session_mode",
    "session_mark", "session_close", "consent_give", "consent_withdraw", "face_sample", "face_save",
}


@pytest.fixture
def payment(records, student, admin):
    return record_payment(
        student.fees.get(), amount=Decimal("5000.00"), mode="Cash", payment_date=datetime.date(2026, 12, 1), by=admin
    )


@pytest.fixture
def doors(records, payment) -> dict[str, str]:
    """The address of every page and action in the project, by name."""

    def walk(patterns):
        for entry in patterns:
            if hasattr(entry, "url_patterns"):
                yield from walk(entry.url_patterns)
            else:
                yield entry

    receipts = {"fee_receipt": [payment.pk], "my_receipt": [payment.pk]}
    found = {}
    for entry in walk(get_resolver().url_patterns):
        ids = (records | receipts).get(SAME_ID.get(entry.name, entry.name))
        assert ids or not entry.pattern.converters, f"Say which id {entry.name} needs."
        found[entry.name] = reverse(entry.name, args=ids)
    return found


def data_rows():
    """Without sessions, because every login writes one."""
    return {table: rows for table, rows in every_row().items() if table != Session._meta.db_table}


def test_logged_out_every_page_except_login_leads_to_login(client, doors):
    before = data_rows()
    for name, url in doors.items():
        if name in OPEN_TO_ALL:
            assert client.get(url).status_code == 200
            continue
        for response in (client.get(url), client.post(url)):
            assert (response.status_code, response.url) == (302, f"/login/?next={url}"), name
    assert data_rows() == before


def test_a_student_gets_403_on_every_admin_page_also_by_post(client, student, doors):
    client.force_login(student.user)
    before = data_rows()
    admin_pages = {name: url for name, url in doors.items() if url.startswith("/manage/")}
    assert len(admin_pages) > 70
    for name, url in admin_pages.items():
        assert (client.get(url).status_code, client.post(url).status_code) == (403, 403), name
    assert data_rows() == before


def test_a_post_without_the_token_is_refused_everywhere(admin, student, doors):
    for user in (admin, student.user):
        client = Client(enforce_csrf_checks=True)
        client.force_login(user)
        before = data_rows()
        for name, url in doors.items():
            assert client.post(url, {"status": "Inactive", "mode": "group", "action": "check"}).status_code == 403, name
        assert data_rows() == before


def test_actions_refuse_get_and_no_page_changes_anything(client, admin, student, doors):
    for user in (admin, student.user):
        client.force_login(user)
        before = data_rows()
        for name, url in doors.items():
            status = client.get(url).status_code
            if name in ONLY_POST and (user == admin or name == "logout"):
                assert status == 405, name
            else:
                assert status in (200, 302, 403, 404), name
        assert data_rows() == before


# ---------- One student and the records of another ----------


@pytest.fixture
def other(records, course, subject, admin):
    """Another student of the same class, with one of everything."""
    other = create_student(
        roll_number="0099", name="Kabir Shah", email="kabir@example.com", course=course, semester=3, section="A",
        academic_year="2026-27", admission_year=2025,
    )[0]
    fee = assign_fee(
        course.fee_structures.get(), [other], due_date=datetime.date(2026, 12, 20), by=admin
    )[0]
    record_payment(fee, amount=Decimal("4321.00"), mode="Cash", payment_date=datetime.date(2026, 12, 2), by=admin)
    save_results([(other, subject, Decimal(31), Decimal(38))], by=admin)
    mark_by_hand(AttendanceSession.objects.get(subject=subject), other, "Present", "No registered face", by=admin)
    give_consent(other, by=admin)
    other.feedback.create(rating=1, feedback_text="Only Kabir wrote this")
    return other


def test_a_student_never_reaches_the_records_of_another(client, student, other, doors):
    client.force_login(student.user)
    theirs = other.fees.get().payments.get()
    assert client.get(reverse("my_receipt", args=[theirs.pk])).status_code == 404
    assert client.get(doors["my_receipt"]).status_code == 200  # their own one opens

    ids = {"id": other.pk, "pk": other.pk, "student": other.pk, "student_id": other.pk, "user": other.user_id, "roll_number": "0099"}
    for name, url in doors.items():
        if url.startswith("/me/") and name != "my_receipt":
            html = client.get(url, ids).content.decode()
            for secret in ("Kabir", "0099", "kabir@example.com", "4,321", "Only Kabir"):
                assert secret not in html, (name, secret)


def test_a_student_can_not_write_into_the_records_of_another(client, student, other, doors):
    client.force_login(student.user)
    others_rows = lambda: [repr(row) for table, rows in data_rows().items() for row in rows if "Kabir" in row or "0099" in row]
    before = others_rows()
    ids = {"id": other.pk, "pk": other.pk, "student": other.pk, "user": other.user_id, "username": "0099", "roll_number": "0099"}

    client.post(doors["profile"], ids | {"mobile": "9000000001", "email": "new@example.com", "name": "Changed", "semester": 5})
    client.post(doors["my_feedback"], ids | {"rating": 5, "feedback_text": "Mine"})
    client.post(doors["password_change"], ids | {"old_password": "x", "new_password1": "Taken-over-1", "new_password2": "Taken-over-1"})
    for name in ("my_fees", "my_results", "my_attendance", "my_attendance_days", "student_dashboard", "my_receipt"):
        assert client.post(doors[name], ids | {"status": "Paid", "amount": 1}).status_code == 405, name

    student.refresh_from_db()
    student.user.refresh_from_db()
    assert (student.user.email, student.user.name, student.semester) == ("new@example.com", "Asha Verma", 3)
    assert other.feedback.count() == 1 and student.feedback.get().feedback_text == "Mine"
    assert others_rows() == before


def test_back_after_logging_out_shows_nothing(client, admin, student, doors):
    """Without no-store the browser keeps the page in memory, and the next person at the computer can go back to it."""
    for user in (admin, student.user):
        client.force_login(user)
        for name, url in doors.items():
            if name != "logout":
                assert "no-store" in client.get(url).headers.get("Cache-Control", ""), name
