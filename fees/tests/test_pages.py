import datetime
import re
from decimal import Decimal

import pytest
from django.urls import reverse
from django.utils import timezone

from core.models import AuditLog
from fees.models import FeePayment, FeeStructure, StudentFee
from fees.services import assign_fee
from students.services import set_student_status

from .conftest import DUE


@pytest.fixture
def office(client, admin):
    client.force_login(admin)
    return client


def text_of(response):
    """The words on the page, without tags and extra spaces."""
    body = re.sub(r"<(script|template)\b.*?</\1>", " ", response.content.decode(), flags=re.S)
    return " ".join(re.sub(r"<[^>]+>", " ", body).replace("&#x27;", "'").split())


# ---------- Fee structures ----------

STRUCTURE = {"academic_year": "2026-27", "semester": 3, "fee_type": "  Tuition   fee ", "amount": "₹ 1,25,000.50"}


def test_add_a_fee_structure(office, course):
    response = office.post(reverse("fee_structure_add"), STRUCTURE | {"course": course.pk})
    assert response.status_code == 302
    structure = FeeStructure.objects.get()
    assert (structure.fee_type, structure.amount) == ("Tuition fee", Decimal("125000.50"))
    assert AuditLog.objects.get().action == "Fee structure changed"
    page = text_of(office.get(reverse("fee_structures")))
    assert "₹1,25,000.50" in page and "Tuition fee" in page


@pytest.mark.parametrize(
    ("change", "message"),
    [
        ({"amount": "0"}, "above ₹0"),
        ({"amount": "-5"}, "above ₹0"),
        ({"amount": "abc"}, "such as 12,500"),
        ({"amount": "1e5"}, "such as 12,500"),
        ({"amount": "NaN"}, "such as 12,500"),
        ({"amount": "10.005"}, "2 decimal places"),
        ({"amount": "999999999"}, "too large"),
        ({"semester": 9}, "only 8 semesters"),
        ({"fee_type": "tuition FEE"}, "already"),
        ({"academic_year": "2026-28"}, "like 2026-27"),
    ],
)
def test_a_structure_that_makes_no_sense_is_refused(office, structure, change, message):
    response = office.post(reverse("fee_structure_add"), STRUCTURE | {"course": structure.course_id, "fee_type": "Lab fee"} | change)
    assert response.status_code == 200 and message in text_of(response)
    assert FeeStructure.objects.count() == 1


def test_a_changed_amount_is_only_for_new_students(office, structure, fee, add_student):
    url = reverse("fee_structure_edit", args=[structure.pk])
    assert "keep the amount they have" in text_of(office.get(url))
    # The course and the rest are fixed once somebody has the fee, whatever the browser sends.
    office.post(url, STRUCTURE | {"course": structure.course_id, "semester": 5, "fee_type": "Other", "amount": "35000"})
    structure.refresh_from_db()
    assert (structure.semester, structure.fee_type, structure.amount) == (3, "Tuition fee", 35000)
    fee.refresh_from_db()
    assert fee.net_amount == 30000
    row = AuditLog.objects.get(action="Fee structure changed")
    assert row.old_value["amount"] == "30000.00" and row.new_value["amount"] == "35000.00"


# ---------- Assigning ----------


def test_assign_to_the_whole_class(office, structure, student, add_student, admin):
    assign_fee(structure, [student], due_date=DUE, by=admin)
    new = add_student("0013", section="B")
    add_student("0014", semester=5)
    add_student("0015", academic_year="2025-26")
    set_student_status(add_student("0016"), active=False, by=admin)
    data = {"structure": structure.pk, "who": "class", "due_date": "2026-12-30"}
    response = office.post(reverse("fee_assign"), data, follow=True)
    assert "Assigned to 1 student. 1 already had it." in text_of(response)
    assert set(StudentFee.objects.values_list("student", flat=True)) == {student.pk, new.pk}
    assert "Everyone in this class already has it" in text_of(office.post(reverse("fee_assign"), data))


def test_assign_to_one_student(office, structure, student, add_student):
    add_student("0013")
    data = {"structure": structure.pk, "who": "student", "roll_number": " 0012 ", "due_date": "2026-12-30"}
    response = office.post(reverse("fee_assign"), data)
    fee = StudentFee.objects.get()
    assert fee.student == student and response.url == reverse("fee_detail", args=[fee.pk])


def test_assigning_explains_mistakes(office, structure, student, admin):
    url = reverse("fee_assign")
    good = {"structure": structure.pk, "who": "student", "roll_number": "0012", "due_date": "2026-12-30"}
    for change, message in (
        ({"structure": ""}, "Choose the fee"),
        ({"roll_number": ""}, "Enter the roll number"),
        ({"roll_number": "9999"}, "No student has the roll number 9999"),
        ({"due_date": ""}, "Enter the due date"),
    ):
        assert message in text_of(office.post(url, good | change))
    set_student_status(student, active=False, by=admin)
    assert "inactive" in text_of(office.post(url, good))
    assert "no active students" in text_of(office.post(url, good | {"who": "class"}))
    set_student_status(student, active=True, by=admin)
    office.post(url, good)
    assert "already has this fee" in text_of(office.post(url, good))
    assert StudentFee.objects.count() == 1


# ---------- The list ----------


def test_the_list_filters_by_status_and_overdue(office, structure, add_student, admin, pay, monkeypatch):
    students = [add_student(f"01{number}", name=name) for number, name in enumerate(["Paid P", "Part Q", "Late R", "New S"])]
    paid, part, late = assign_fee(structure, students[:3], due_date=DUE, by=admin)
    assign_fee(structure, students[3:], due_date=datetime.date(2027, 1, 30), by=admin)
    pay(paid, "30000")
    pay(part, "1000")
    monkeypatch.setattr("fees.services.timezone.localdate", lambda: datetime.date(2026, 12, 21))

    def names(**filters):
        return [row.student.user.name for row in office.get(reverse("fees"), filters).context["page_obj"]]

    assert names() == ["Paid P", "Part Q", "Late R", "New S"]
    assert (names(status="Paid"), names(status="Partial")) == (["Paid P"], ["Part Q"])
    assert names(status="Pending") == ["Late R", "New S"]
    assert names(status="Overdue") == ["Part Q", "Late R"]
    assert names(status="Overdue", q="late") == ["Late R"] and names(semester=1) == []
    assert names(status="nonsense") == names()
    counts = {entry["name"]: entry["count"] for entry in office.get(reverse("fees")).context["statuses"]}
    assert counts == {"All": 4, "Paid": 1, "Partial": 1, "Pending": 2, "Overdue": 2}


def test_the_lists_need_the_same_queries_for_more_rows(office, structure, add_student, admin, pay, django_assert_max_num_queries):
    fees = assign_fee(structure, [add_student(f"02{number:02}") for number in range(12)], due_date=DUE, by=admin)
    for fee in fees:
        pay(fee, "100")
    for name in ("fees", "fee_payments"):
        with django_assert_max_num_queries(14):
            office.get(reverse(name))


def test_empty_pages_say_what_to_do(office):
    assert "No fees yet" in text_of(office.get(reverse("fees")))
    assert "No payments yet" in text_of(office.get(reverse("fee_payments")))
    assert "No fee structures yet" in text_of(office.get(reverse("fee_structures")))


# ---------- Payments ----------


def payment_data(**changes):
    return {
        "amount": "5,000", "mode": "Cash", "payment_date": timezone.localdate().isoformat(), "reference": "",
        "pending_seen": "30000.00",
    } | changes


def test_record_a_payment_and_open_its_receipt(office, fee):
    response = office.post(reverse("fee_pay", args=[fee.pk]), payment_data(), follow=True)
    payment = FeePayment.objects.get()
    page = text_of(response)
    assert "₹5,000.00 recorded" in page and payment.receipt_number in page and "₹25,000.00" in page
    receipt = office.get(reverse("fee_receipt", args=[payment.pk]))
    assert receipt["Content-Type"] == "application/pdf" and payment.receipt_number in receipt["Content-Disposition"]
    assert b"".join(receipt.streaming_content).startswith(b"%PDF")


@pytest.mark.parametrize(
    ("change", "message"),
    [
        ({"amount": "30,000.01"}, "₹0.01 more than the pending ₹30,000.00"),
        ({"amount": "0"}, "above ₹0"),
        ({"amount": ""}, "Enter the amount"),
        ({"mode": "UPI"}, "transaction reference"),
        ({"mode": "Card"}, "Choose"),
        ({"payment_date": "2999-01-01"}, "future"),
        ({"pending_seen": "29000.00"}, "It is now ₹30,000.00"),
        ({"pending_seen": ""}, "Load the page again"),
    ],
)
def test_a_payment_that_is_refused_says_why_and_saves_nothing(office, fee, change, message):
    response = office.post(reverse("fee_pay", args=[fee.pk]), payment_data(**change))
    assert response.status_code == 200 and message in text_of(response)
    assert not FeePayment.objects.exists()


def test_after_a_changed_balance_the_form_can_be_sent_again(office, fee, pay):
    url = reverse("fee_pay", args=[fee.pk])
    pay(fee, "1000")
    page = office.post(url, payment_data())
    assert 'value="29000.00"' in page.content.decode()  # the hidden balance is the new one
    office.post(url, payment_data(pending_seen="29000.00"))
    assert FeePayment.objects.count() == 2


def test_a_paid_fee_has_no_payment_form(office, fee, pay):
    pay(fee, "30000")
    assert office.get(reverse("fee_pay", args=[fee.pk])).url == reverse("fee_detail", args=[fee.pk])
    assert reverse("fee_pay", args=[fee.pk]) not in office.get(reverse("fee_detail", args=[fee.pk])).content.decode()


def test_payment_history_is_searched_by_name_receipt_and_reference(office, fee, pay):
    pay(fee, "100", mode="UPI", reference="UTR778")
    cash = pay(fee, "200")

    def found(**filters):
        return [str(payment.amount_paid) for payment in office.get(reverse("fee_payments"), filters).context["page_obj"]]

    assert found() == ["200.00", "100.00"]  # the newest first
    assert found(q="utr778") == found(mode="UPI") == ["100.00"]
    assert found(q=cash.receipt_number) == ["200.00"] and found(q="asha") == ["200.00", "100.00"]


# ---------- Concession and due dates ----------


def terms_data(*rows, **changes):
    data = {"concession": "0", "reason": "", "plan": "parts" if rows else "one", "due_date": "2026-12-20"}
    data |= {"form-TOTAL_FORMS": max(len(rows), 1), "form-INITIAL_FORMS": 0, "form-0-amount": "", "form-0-due_date": ""}
    for number, (amount, due_date) in enumerate(rows):
        data |= {f"form-{number}-amount": amount, f"form-{number}-due_date": due_date}
    return data | changes


def test_set_a_concession_with_instalments(office, fee):
    url = reverse("fee_terms", args=[fee.pk])
    rows = [("10,000", "2026-12-01"), ("", ""), ("15,000", "2027-01-15")]  # an empty row is left out
    response = office.post(url, terms_data(*rows, concession="5,000", reason="Merit"), follow=True)
    page = text_of(response)
    assert "₹25,000.00" in page and "15 Jan 2027" in page
    assert [str(part.amount) for part in fee.installments.all()] == ["10000.00", "15000.00"]
    form_page = office.get(url).content.decode()
    assert 'value="10000.00"' in form_page and 'value="2027-01-15"' in form_page


@pytest.mark.parametrize(
    ("rows", "change", "message"),
    [
        ([("10000", "2026-12-01")], {}, "₹20,000.00 is missing"),
        ([("10000", ""), ("20000", "2026-12-01")], {}, "Enter the due date"),
        ([("", "2026-12-01"), ("30000", "2026-12-01")], {}, "Enter the amount"),
        ([("", ""), ("", "")], {}, "Add at least one instalment"),
        ([], {"due_date": ""}, "Enter the due date"),
        ([], {"concession": "100"}, "reason"),
        ([], {"concession": "30001", "reason": "Merit"}, "₹30,000.00 or less"),
    ],
)
def test_terms_that_do_not_fit_say_why_and_change_nothing(office, fee, rows, change, message):
    response = office.post(reverse("fee_terms", args=[fee.pk]), terms_data(*rows, **change))
    assert response.status_code == 200 and message in text_of(response)
    fee.refresh_from_db()
    assert (fee.net_amount, fee.installments.count()) == (30000, 0)


def test_too_many_instalments_are_refused(office, fee):
    rows = [("100", "2026-12-01")] * 13
    assert "at most 12" in text_of(office.post(reverse("fee_terms", args=[fee.pk]), terms_data(*rows)))


# ---------- The student ----------


def test_a_student_sees_the_own_fees(client, student, fee, pay, set_plan):
    set_plan(fee, ("10000", 12, 1), ("15000", 12, 20), concession="5000")
    payment = pay(fee, "4000", mode="UPI", reference="UTR778")
    client.force_login(student.user)
    page = text_of(client.get(reverse("my_fees")))
    for words in ("Tuition fee", "₹30,000.00", "₹5,000.00", "₹25,000.00", "₹4,000.00", "₹21,000.00", "20 Dec 2026",
                  payment.receipt_number):
        assert words in page
    receipt = client.get(reverse("my_receipt", args=[payment.pk]))
    assert receipt["Content-Disposition"].startswith("attachment")


def test_a_student_gets_404_for_the_receipt_of_somebody_else(client, structure, fee, pay, add_student, admin):
    other = add_student("0013")
    other.user.must_change_password = False
    other.user.save()
    payment = pay(fee, "4000")
    client.force_login(other.user)
    assert client.get(reverse("my_receipt", args=[payment.pk])).status_code == 404
    assert client.get(reverse("fee_receipt", args=[payment.pk])).status_code == 403
    assert "No fees yet" in text_of(client.get(reverse("my_fees")))


def test_a_student_can_change_nothing(client, student, structure, fee):
    client.force_login(student.user)
    for name, args, data in (
        ("fee_pay", [fee.pk], payment_data()), ("fee_terms", [fee.pk], terms_data(concession="30000", reason="x")),
        ("fee_structure_edit", [structure.pk], STRUCTURE), ("fee_assign", [], {}), ("fee_structure_add", [], {}),
    ):
        assert client.post(reverse(name, args=args), data).status_code == 403
    assert client.post(reverse("my_fees"), payment_data()).status_code == 405
    fee.refresh_from_db()
    assert fee.net_amount == 30000 and not FeePayment.objects.exists()


def test_the_student_page_of_the_admin_lists_the_fees(office, student, fee, pay):
    pay(fee, "4000")
    page = office.get(reverse("student_detail", args=[student.pk]))
    assert "₹26,000.00" in text_of(page) and reverse("fee_detail", args=[fee.pk]) in page.content.decode()


def test_a_fee_type_or_reference_that_would_print_wrongly_is_refused(office, course, fee):
    details = {"fee_type": "शुल्क", "amount": "500", "course": course.pk, "semester": "3", "academic_year": "2026-27"}
    assert "Use English letters, because this fee type is printed" in office.post(reverse("fee_structure_add"), details).content.decode()
    payment = {"amount": "500", "payment_date": "2026-12-01", "mode": "UPI", "reference": "भुगतान", "pending_seen": "30000"}
    text = office.post(reverse("fee_pay", args=[fee.pk]), payment).content.decode()
    assert "Use English letters, because this reference is printed" in text and not fee.payments.exists()
