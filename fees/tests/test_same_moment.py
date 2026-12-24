"""Two people pressing the button at once. Uses a real database file with the app's own settings,
because the in-memory test database can't make two connections wait for each other."""
import sqlite3
import time
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from decimal import Decimal
from threading import Barrier

import pytest
from django.db import connection, connections

from fees import services
from fees.models import FeePayment, StudentFee
from fees.services import FeeError

pytestmark = pytest.mark.django_db(transaction=True)


@pytest.fixture
def at_once(fee, tmp_path, monkeypatch):
    """Runs the calls in threads, each with its own connection to a copy of the test database."""
    path = tmp_path / "copy.sqlite3"
    with closing(sqlite3.connect(path)) as copy:
        connection.connection.backup(copy)
        # Like the real file, which has been in this mode since its first migrate. Switching a new file is not safe at once.
        copy.execute("PRAGMA journal_mode=WAL")
    monkeypatch.setitem(connections.settings["default"], "NAME", str(path))

    # A pause between reading the balance and saving gives the other thread every chance to get in between.
    read = services.describe_fee

    def slow_read(*args):
        account = read(*args)
        time.sleep(0.05)
        return account

    monkeypatch.setattr(services, "describe_fee", slow_read)

    def at_once(*calls):
        start = Barrier(len(calls))

        def run(call):
            try:
                start.wait(timeout=10)
                call()
                return "saved"
            except FeeError as error:
                return str(error)
            finally:
                connections["default"].close()

        with ThreadPoolExecutor(len(calls)) as threads:
            return list(threads.map(run, calls))

    return at_once


def in_the_copy(read):
    """Reads through a new connection, because this thread still has the in-memory one."""

    def run():
        try:
            return read()
        finally:
            connections["default"].close()

    with ThreadPoolExecutor(1) as thread:
        return thread.submit(run).result()


def test_two_payments_together_never_go_above_the_pending_balance(fee, pay, at_once):
    answers = at_once(lambda: pay(fee, "20000"), lambda: pay(fee, "20000"))
    assert sorted(answer == "saved" for answer in answers) == [False, True]
    assert any("₹10,000.00 more than the pending ₹10,000.00" in answer for answer in answers)
    saved, status = in_the_copy(
        lambda: ([payment.amount_paid for payment in FeePayment.objects.all()], StudentFee.objects.get().status)
    )
    assert saved == [Decimal("20000.00")] and status == "Partial"


def test_ten_payments_at_once_stop_exactly_at_the_balance(fee, pay, at_once):
    answers = at_once(*[lambda: pay(fee, "4000")] * 10)
    assert answers.count("saved") == 7  # 7 x 4,000 is 28,000, and the next one would pass 30,000
    receipts = in_the_copy(lambda: list(FeePayment.objects.values_list("receipt_number", flat=True)))
    assert len(set(receipts)) == 7


def test_the_same_form_sent_twice_at_once_is_saved_once(fee, pay, at_once):
    send = lambda: pay(fee, "5000", pending_seen=Decimal("30000.00"))  # noqa: E731
    assert at_once(send, send).count("saved") == 1


def test_a_payment_and_a_concession_at_once_never_leave_more_paid_than_owed(fee, pay, set_plan, at_once):
    answers = at_once(lambda: pay(fee, "20000"), lambda: set_plan(fee, concession="15000"))
    assert answers.count("saved") == 1
    net, paid = in_the_copy(lambda: (
        StudentFee.objects.get().net_amount, sum(payment.amount_paid for payment in FeePayment.objects.all())
    ))
    assert paid <= net
