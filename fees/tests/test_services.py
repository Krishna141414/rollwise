import datetime
from decimal import Decimal

import pytest
from django.utils import timezone

from academics.models import Course
from core.models import AuditLog
from fees.models import FeePayment, StudentFee
from fees.services import (
    FeeError, add_up, assign_fee, describe_fee, every_account, overdue_fees, record_payment,
)

from .conftest import DUE

BEFORE, AFTER = DUE - datetime.timedelta(days=1), DUE + datetime.timedelta(days=1)


def numbers(fee, today=BEFORE):
    """What the database says now: net, paid, pending and status."""
    fee = StudentFee.objects.get(pk=fee.pk)
    account = describe_fee(fee, today)
    assert fee.status == account.status  # the stored status never disagrees with the numbers
    return str(fee.net_amount), str(account.paid), str(account.pending), fee.status


# ---------- Net, pending and status ----------


def test_nothing_part_and_full_payment(fee, pay):
    assert numbers(fee) == ("30000.00", "0.00", "30000.00", "Pending")
    pay(fee, "10000")
    assert numbers(fee) == ("30000.00", "10000.00", "20000.00", "Partial")
    pay(fee, "20000")
    assert numbers(fee) == ("30000.00", "30000.00", "0.00", "Paid")


def test_one_paisa_short_is_still_partial(fee, pay):
    pay(fee, "29999.99")
    assert numbers(fee) == ("30000.00", "29999.99", "0.01", "Partial")
    pay(fee, "0.01")
    assert numbers(fee)[3] == "Paid"


def test_many_small_payments_add_up_exactly(fee, pay):
    """Ten times 0.1 is not 1 with floats."""
    for _ in range(10):
        pay(fee, "0.10")
    assert numbers(fee) == ("30000.00", "1.00", "29999.00", "Partial")


# ---------- Payments that are refused ----------


def test_one_paisa_above_pending_is_refused(fee, pay):
    pay(fee, "22000")
    with pytest.raises(FeeError, match=r"₹0\.01 more than the pending ₹8,000\.00\. Enter ₹8,000\.00 or less"):
        pay(fee, "8000.01")
    assert numbers(fee) == ("30000.00", "22000.00", "8000.00", "Partial")
    assert FeePayment.objects.count() == 1


@pytest.mark.parametrize("amount", ["0", "-1", "-0.01"])
def test_zero_and_less_are_refused(fee, pay, amount):
    with pytest.raises(FeeError, match="above ₹0"):
        pay(fee, amount)
    assert not FeePayment.objects.exists()


def test_a_paid_fee_takes_nothing_more(fee, pay):
    pay(fee, "30000")
    with pytest.raises(FeeError, match="already paid"):
        pay(fee, "0.01")


def test_an_amount_finer_than_a_paisa_is_refused(fee, pay):
    with pytest.raises(FeeError, match="2 decimal places"):
        pay(fee, "100.005")
    assert not FeePayment.objects.exists() and numbers(fee)[3] == "Pending"


def test_a_float_is_refused(fee, admin):
    with pytest.raises(TypeError):
        record_payment(fee, amount=100.1, mode="Cash", payment_date=BEFORE, by=admin)


def test_a_payment_in_the_future_is_refused(fee, pay):
    with pytest.raises(FeeError, match="future"):
        pay(fee, "100", payment_date=timezone.localdate() + datetime.timedelta(days=1))


@pytest.mark.parametrize("mode", ["UPI", "Bank"])
def test_upi_and_bank_need_a_reference(fee, pay, mode):
    with pytest.raises(FeeError, match="transaction reference"):
        pay(fee, "100", mode=mode, reference="  ")
    assert pay(fee, "100", mode=mode, reference=" 612345 ").transaction_reference == "612345"


def test_a_form_sent_twice_is_saved_once(fee, pay):
    """Both clicks saw ₹30,000 pending, so the second one is not a new payment."""
    pay(fee, "5000", pending_seen=Decimal("30000.00"))
    with pytest.raises(FeeError, match=r"now ₹25,000\.00"):
        pay(fee, "5000", pending_seen=Decimal("30000.00"))
    assert FeePayment.objects.count() == 1


def test_an_old_copy_of_the_fee_can_not_overpay(fee, pay):
    old_copy = StudentFee.objects.get(pk=fee.pk)
    pay(fee, "30000")
    with pytest.raises(FeeError):
        pay(old_copy, "1")


# ---------- Receipt numbers and audit ----------


def test_receipt_numbers_count_up_within_the_year(fee, pay):
    year = timezone.localdate().year
    assert [pay(fee, "1").receipt_number for _ in range(11)] == [f"R{year}-{number:05}" for number in range(1, 12)]


def test_receipt_numbers_start_again_each_year_and_pass_99999(fee, pay, monkeypatch):
    first = pay(fee, "1")
    FeePayment.objects.filter(pk=first.pk).update(receipt_number="R2030-99999")
    monkeypatch.setattr("fees.services.timezone.localdate", lambda: datetime.date(2030, 1, 2))
    assert pay(fee, "1", payment_date=BEFORE).receipt_number == "R2030-100000"
    assert pay(fee, "1", payment_date=BEFORE).receipt_number == "R2030-100001"
    monkeypatch.setattr("fees.services.timezone.localdate", lambda: datetime.date(2031, 1, 2))
    assert pay(fee, "1", payment_date=BEFORE).receipt_number == "R2031-00001"


def test_a_payment_writes_an_audit_row(fee, pay, admin):
    payment = pay(fee, "5000", mode="UPI", reference="612345")
    row = AuditLog.objects.get(action="Payment recorded")
    assert (row.user, row.target_type, row.target_id) == (admin, "FeePayment", str(payment.pk))
    assert row.new_value == {"receipt": payment.receipt_number, "amount": "5000.00", "mode": "UPI"}


# ---------- Concession ----------


def test_net_is_total_minus_concession(fee, pay, set_plan):
    set_plan(fee, concession="4999.50")
    assert numbers(fee) == ("25000.50", "0.00", "25000.50", "Pending")
    pay(fee, "25000.50")
    assert numbers(fee)[3] == "Paid"


def test_a_full_concession_is_paid_and_never_overdue(fee, set_plan):
    set_plan(fee, concession="30000")
    assert numbers(fee) == ("0.00", "0.00", "0.00", "Paid")
    assert not describe_fee(StudentFee.objects.get(), AFTER).is_overdue


def test_a_concession_may_go_down_to_what_is_paid_and_not_below(fee, pay, set_plan):
    pay(fee, "20000")
    with pytest.raises(FeeError, match=r"already paid ₹20,000\.00.*₹10,000\.00 or less"):
        set_plan(fee, concession="10000.01")
    assert numbers(fee) == ("30000.00", "20000.00", "10000.00", "Partial")
    set_plan(fee, concession="10000")
    assert numbers(fee) == ("20000.00", "20000.00", "0.00", "Paid")


def test_taking_a_concession_back_makes_a_paid_fee_partial_again(fee, pay, set_plan):
    set_plan(fee, concession="10000")
    pay(fee, "20000")
    set_plan(fee, concession="0")
    assert numbers(fee) == ("30000.00", "20000.00", "10000.00", "Partial")


@pytest.mark.parametrize(("concession", "message"), [("-1", "₹0 or more"), ("30000.01", r"₹30,000\.00 or less")])
def test_a_concession_has_to_be_within_the_total(fee, set_plan, concession, message):
    with pytest.raises(FeeError, match=message):
        set_plan(fee, concession=concession)


def test_a_changed_concession_needs_a_reason_and_writes_an_audit_row(fee, set_plan):
    with pytest.raises(FeeError, match="reason"):
        set_plan(fee, concession="5000", reason=" ")
    set_plan(fee, concession="5000", reason="Merit")
    row = AuditLog.objects.get(action="Concession changed")
    assert row.reason == "Merit" and row.target_id == str(fee.pk)
    assert row.old_value["concession"] == "0.00" and row.new_value["concession"] == "5000.00"
    set_plan(fee, concession="5000", reason="")  # nothing changed, so nothing to explain
    assert AuditLog.objects.filter(action="Concession changed").count() == 1


# ---------- Instalments ----------


def parts(fee, today=BEFORE):
    account = describe_fee(StudentFee.objects.get(pk=fee.pk), today)
    return [(part.number, str(part.amount), str(part.covered), part.is_overdue) for part in account.installments]


def test_instalments_have_to_add_up_to_the_net_fee(fee, set_plan):
    for amounts in (("10000", "19999.99"), ("10000", "20000.01")):
        with pytest.raises(FeeError, match=r"₹0\.01"):
            set_plan(fee, *((amount, 12, day) for day, amount in enumerate(amounts, start=1)))
    assert not fee.installments.exists()
    set_plan(fee, ("10000", 12, 1), ("20000", 12, 20))
    assert parts(fee) == [(1, "10000.00", "0.00", True), (2, "20000.00", "0.00", False)]


def test_with_a_concession_the_instalments_add_up_to_what_is_left(fee, set_plan):
    with pytest.raises(FeeError, match=r"add up to ₹30,000\.00.*net fee is ₹24,000\.00"):
        set_plan(fee, ("10000", 12, 1), ("20000", 12, 20), concession="6000")
    set_plan(fee, ("8000", 12, 1), ("16000", 12, 20), concession="6000")
    assert numbers(fee)[0] == "24000.00" and [part[1] for part in parts(fee)] == ["8000.00", "16000.00"]


def test_a_new_concession_does_not_keep_instalments_that_no_longer_add_up(fee, set_plan):
    set_plan(fee, ("10000", 12, 1), ("20000", 12, 20))
    with pytest.raises(FeeError, match="add up"):
        set_plan(fee, ("10000", 12, 1), ("20000", 12, 20), concession="5000")
    assert numbers(fee)[0] == "30000.00" and len(parts(fee)) == 2


def test_a_part_payment_covers_the_earliest_instalment_first(fee, pay, set_plan):
    set_plan(fee, ("8000", 12, 1), ("8000", 12, 20), ("8000", 12, 31), concession="6000")
    pay(fee, "5000")
    assert [part[2] for part in parts(fee)] == ["5000.00", "0.00", "0.00"]
    pay(fee, "7500")
    assert [part[2] for part in parts(fee)] == ["8000.00", "4500.00", "0.00"]
    pay(fee, "11500")
    assert [part[2] for part in parts(fee)] == ["8000.00", "8000.00", "8000.00"]
    assert numbers(fee)[3] == "Paid"


def test_the_earliest_goes_by_date_and_not_by_the_order_typed(fee, pay, set_plan):
    set_plan(fee, ("20000", 12, 31), ("10000", 12, 1))
    pay(fee, "10000")
    assert parts(fee) == [(1, "10000.00", "10000.00", False), (2, "20000.00", "0.00", False)]


@pytest.mark.parametrize("amount", ["0", "-100"])
def test_an_instalment_has_to_be_above_zero(fee, set_plan, amount):
    with pytest.raises(FeeError, match="above ₹0"):
        set_plan(fee, (amount, 12, 1), (str(30000 - int(amount)), 12, 20))


def test_instalments_can_be_replaced_and_removed(fee, pay, set_plan):
    set_plan(fee, ("10000", 12, 1), ("20000", 12, 20))
    pay(fee, "12000")
    set_plan(fee, ("15000", 12, 5), ("10000", 12, 15), ("5000", 12, 25))
    assert [part[2] for part in parts(fee)] == ["12000.00", "0.00", "0.00"]
    assert StudentFee.objects.get().due_date == datetime.date(2026, 12, 25)
    set_plan(fee, due_date=AFTER)
    assert parts(fee) == [] and StudentFee.objects.get().due_date == AFTER


def test_moving_a_due_date_writes_an_audit_row(fee, set_plan):
    set_plan(fee, due_date=DUE, reason="")
    assert not AuditLog.objects.filter(action="Due dates changed").exists()
    set_plan(fee, ("10000", 12, 1), ("20000", 12, 31), reason="")
    row = AuditLog.objects.get(action="Due dates changed")
    assert row.old_value == {"concession": "0.00", "net": "30000.00", "due": [["30000.00", "2026-12-20"]]}
    assert row.new_value["due"] == [["10000.00", "2026-12-01"], ["20000.00", "2026-12-31"]]


# ---------- Overdue ----------


def test_not_overdue_on_the_due_date_but_the_day_after(fee, pay):
    def overdue(today):
        account = describe_fee(StudentFee.objects.get(pk=fee.pk), today)
        listed = overdue_fees(StudentFee.objects.all(), today)
        assert listed == ([fee.pk] if account.is_overdue else [])  # the filter and the page agree
        return account.is_overdue, str(account.overdue)

    assert overdue(BEFORE) == overdue(DUE) == (False, "0.00")
    assert overdue(AFTER) == (True, "30000.00")
    pay(fee, "29999.99")
    assert overdue(AFTER) == (True, "0.01") and numbers(fee, AFTER)[3] == "Partial"  # a flag, not a status
    pay(fee, "0.01")
    assert overdue(AFTER) == (False, "0.00")


def test_only_the_instalment_past_its_date_is_overdue(fee, pay, set_plan):
    set_plan(fee, ("10000", 12, 10), ("20000", 12, 20), concession="0")

    def overdue(day):
        fresh, today = StudentFee.objects.get(pk=fee.pk), datetime.date(2026, 12, day)
        assert overdue_fees(StudentFee.objects.all(), today) == ([fee.pk] if describe_fee(fresh, today).is_overdue else [])
        return str(describe_fee(fresh, today).overdue)

    assert (overdue(10), overdue(11)) == ("0.00", "10000.00")
    pay(fee, "4000")
    assert overdue(11) == "6000.00"
    pay(fee, "6000")
    assert (overdue(11), overdue(20), overdue(21)) == ("0.00", "0.00", "20000.00")


def test_the_next_due_date_is_the_first_one_not_covered(fee, pay, set_plan):
    set_plan(fee, ("10000", 12, 10), ("20000", 12, 20))

    def next_due():
        account = describe_fee(StudentFee.objects.get(pk=fee.pk), BEFORE)
        return account.next_due and (str(account.next_due.pending), account.next_due.due_date.day)

    assert next_due() == ("10000.00", 10)
    pay(fee, "15000")
    assert next_due() == ("15000.00", 20)
    pay(fee, "15000")
    assert next_due() is None


# ---------- What a receipt keeps ----------


def test_a_payment_remembers_the_balance_and_instalments_of_that_moment(fee, pay, set_plan):
    set_plan(fee, ("10000", 12, 1), ("10000", 12, 20), ("10000", 12, 31))
    payments = [pay(fee, amount) for amount in ("4000", "6000", "13000")]
    set_plan(fee, concession="5000")  # a later change must not rewrite old receipts
    saved = [FeePayment.objects.get(pk=payment.pk) for payment in payments]
    assert [str(payment.pending_after) for payment in saved] == ["26000.00", "20000.00", "7000.00"]
    assert [payment.installment_note for payment in saved] == [
        "Part of instalment 1 of 3",
        "Rest of instalment 1 of 3",
        "Instalment 2 of 3, part of instalment 3 of 3",
    ]


def test_without_instalments_there_is_no_note(fee, pay):
    assert pay(fee, "100").installment_note == ""


# ---------- Assigning ----------


def test_assigning_copies_the_amount_and_skips_who_has_it(structure, student, add_student, admin):
    other = add_student("0013")
    assert [fee.student for fee in assign_fee(structure, [student], due_date=DUE, by=admin)] == [student]
    structure.amount = Decimal("40000.00")
    structure.save()
    (new,) = assign_fee(structure, [student, other], due_date=AFTER, by=admin)
    new.refresh_from_db()
    assert (new.student, new.total_amount, new.net_amount, new.due_date) == (other, 40000, 40000, AFTER)
    old = student.fees.get()
    assert (old.total_amount, old.due_date) == (30000, DUE)
    rows = AuditLog.objects.filter(action="Fee assigned").order_by("pk")
    assert [row.new_value for row in rows] == [
        {"students": 1, "amount": "30000.00", "due_date": "2026-12-20"},
        {"students": 1, "amount": "40000.00", "due_date": "2026-12-21"},
    ]
    assert assign_fee(structure, [student, other], due_date=AFTER, by=admin) == [] and rows.count() == 2


def test_a_student_of_another_course_is_refused(structure, student, admin, course):
    student.course = Course.objects.create(
        department=course.department, course_name="B.Sc", duration=3, total_semesters=6
    )
    student.save()
    with pytest.raises(FeeError, match="B.Tech CSE"):
        assign_fee(structure, [student], due_date=DUE, by=admin)


# ---------- Many fees at once ----------


def test_the_totals_add_up_every_account(structure, add_student, admin, pay, set_plan):
    first, second, third = (add_student(f"CS{number}") for number in range(3))
    fees = assign_fee(structure, [first, second, third], due_date=DUE, by=admin)
    pay(fees[0], "30000")
    set_plan(fees[1], ("0.10", 11, 1), ("24999.80", 12, 30), concession="5000.10")
    pay(fees[2], "0.20")
    found = every_account(StudentFee.objects.all())
    assert {fee.pk: fee.account for fee in found} == {fee.pk: describe_fee(fee) for fee in StudentFee.objects.all()}
    totals = add_up(found)
    assert (totals.total, totals.concession) == (Decimal("90000.00"), Decimal("5000.10"))
    assert (totals.paid, totals.pending) == (Decimal("30000.20"), Decimal("54999.70"))
    assert (totals.net, totals.paid_percent) == (Decimal("84999.90"), Decimal("35.2"))
    assert totals.next_fee == fees[1]
    assert add_up([]).paid_percent is None and add_up([]).next_fee is None and add_up([]).pending == 0


def test_many_accounts_do_not_send_every_id_to_the_database(fee, django_assert_num_queries):
    """SQLite takes 32,766 values in one query. 2,000 students reach that many fees in about four years."""
    with django_assert_num_queries(3) as found:
        every_account(StudentFee.objects.all())
    assert not [query["sql"] for query in found.captured_queries if f"IN ({fee.pk}" in query["sql"]]


def test_nearly_everything_paid_does_not_say_100(structure, student, admin, pay):
    fee = assign_fee(structure, [student], due_date=DUE, by=admin)[0]
    pay(fee, "29999.99")
    assert add_up(every_account(StudentFee.objects.all())).paid_percent == Decimal("99.9")
    pay(fee, "0.01")
    assert add_up(every_account(StudentFee.objects.all())).paid_percent == 100
