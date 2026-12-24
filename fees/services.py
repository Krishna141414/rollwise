"""Every fee rule and all the fee maths. Views and commands only call these functions."""
import datetime
from collections import defaultdict
from collections.abc import Iterable
from dataclasses import dataclass
from decimal import Decimal

from django.db import transaction
from django.db.models import Q, QuerySet
from django.utils import timezone

from accounts.models import User
from core.models import AuditLog, Status
from core.money import PAISA, ZERO, is_whole_paise, rupees
from core.services import record_audit
from students.models import Student

from .models import FeeInstallment, FeePayment, FeeStructure, StudentFee

PaymentStatus = StudentFee.PaymentStatus


class FeeError(Exception):
    """The message is safe to show. `field` names the input it is about, if there is one."""

    def __init__(self, message: str, field: str | None = None):
        super().__init__(message)
        self.field = field


# ---------- The maths ----------


@dataclass(frozen=True)
class Part:
    """An instalment, or the whole net fee when there are none."""

    number: int
    amount: Decimal
    due_date: datetime.date
    covered: Decimal
    is_overdue: bool

    @property
    def pending(self) -> Decimal:
        return self.amount - self.covered

    @property
    def status(self) -> PaymentStatus:
        return payment_status(self.amount, self.covered)


@dataclass(frozen=True)
class Account:
    """What a student owes for one fee on one day."""

    net: Decimal
    paid: Decimal
    parts: list[Part]
    has_installments: bool

    @property
    def pending(self) -> Decimal:
        return self.net - self.paid

    @property
    def status(self) -> PaymentStatus:
        return payment_status(self.net, self.paid)

    @property
    def installments(self) -> list[Part]:
        return self.parts if self.has_installments else []

    @property
    def overdue(self) -> Decimal:
        return sum((part.pending for part in self.parts if part.is_overdue), ZERO)

    @property
    def is_overdue(self) -> bool:
        return self.overdue > 0

    @property
    def next_due(self) -> Part | None:
        return next((part for part in self.parts if part.pending), None)


def payment_status(net: Decimal, paid: Decimal) -> PaymentStatus:
    if paid >= net:
        return PaymentStatus.PAID
    return PaymentStatus.PARTIAL if paid else PaymentStatus.PENDING


def describe_fee(fee: StudentFee, today: datetime.date | None = None) -> Account:
    """Prefetch payments and installments for lists."""
    return account_of(fee, fee.payments.all(), fee.installments.all(), today or timezone.localdate())


def account_of(
    fee: StudentFee, payments: Iterable[FeePayment], installments: Iterable[FeeInstallment], today: datetime.date
) -> Account:
    """Adds up in Python, because SQLite adds decimals as floats."""
    paid = sum((payment.amount_paid for payment in payments), ZERO)
    installments = list(installments)
    planned = [(part.number, part.amount, part.due_date) for part in installments]
    parts, left = [], paid
    for number, amount, due_date in planned or [(1, fee.net_amount, fee.due_date)]:
        covered = min(left, amount)  # the earliest first
        left -= covered
        parts.append(Part(number, amount, due_date, covered, is_overdue=due_date < today and covered < amount))
    return Account(fee.net_amount, paid, parts, has_installments=bool(installments))


def overdue_fees(fees, today: datetime.date | None = None) -> list[int]:
    """The ids of the overdue ones. The database narrows them down by date, and describe_fee decides."""
    today = today or timezone.localdate()
    late = (
        fees.exclude(status=PaymentStatus.PAID)
        .filter(Q(due_date__lt=today) | Q(installments__due_date__lt=today))
        .distinct().prefetch_related("payments", "installments")
    )
    return [fee.pk for fee in late if describe_fee(fee, today).is_overdue]


def fees_with_details(fees=StudentFee.objects):
    """Everything describe_fee and the pages read, in the same few queries for any number of fees."""
    return fees.select_related("student__user", "fee_structure__course").prefetch_related("payments", "installments")


def with_accounts(fees) -> list[StudentFee]:
    fees = list(fees)
    for fee in fees:
        fee.account = describe_fee(fee)
    return fees


def every_account(fees: QuerySet) -> list[StudentFee]:
    """with_accounts for a whole college. A prefetch would send every fee id, and SQLite takes 32,766 of them at most."""
    payments, installments = defaultdict(list), defaultdict(list)
    for records, found in ((FeePayment.objects, payments), (FeeInstallment.objects, installments)):
        for record in records.filter(student_fee__in=fees.order_by().values("pk")):
            found[record.student_fee_id].append(record)
    today, fees = timezone.localdate(), list(fees)
    for fee in fees:
        fee.account = account_of(fee, payments[fee.pk], installments[fee.pk], today)
    return fees


@dataclass(frozen=True)
class Totals:
    total: Decimal
    concession: Decimal
    paid: Decimal
    pending: Decimal
    overdue: Decimal
    next_fee: StudentFee | None  # the one that has to be paid first

    @property
    def net(self) -> Decimal:
        return self.total - self.concession

    @property
    def paid_percent(self) -> Decimal | None:
        """Cut to one decimal, never rounded up, so it says 100 only when everything is paid."""
        return Decimal(int(1000 * self.paid / self.net)) / 10 if self.net else None


def add_up(fees: Iterable[StudentFee]) -> Totals:
    """For fees that already have their account."""
    fees = list(fees)
    due = [fee for fee in fees if fee.account.next_due]
    return Totals(
        total=sum((fee.total_amount for fee in fees), ZERO),
        concession=sum((fee.concession for fee in fees), ZERO),
        paid=sum((fee.account.paid for fee in fees), ZERO),
        pending=sum((fee.account.pending for fee in fees), ZERO),
        overdue=sum((fee.account.overdue for fee in fees), ZERO),
        next_fee=min(due, key=lambda fee: fee.account.next_due.due_date, default=None),
    )


def paid_by_mode(payments: Iterable[FeePayment]) -> dict[str, Decimal]:
    """Every way to pay with its amount, also when nobody has used it yet."""
    amounts = {mode.label: ZERO for mode in FeePayment.Mode}
    for payment in payments:
        amounts[payment.get_payment_mode_display()] += payment.amount_paid
    return amounts


def fees_of_student(student: Student) -> list[StudentFee]:
    return with_accounts(fees_with_details().filter(student=student).order_by(
        "-fee_structure__academic_year", "-fee_structure__semester", "fee_structure__fee_type"
    ))


# ---------- Changes ----------


def locked(fee: StudentFee) -> StudentFee:
    """Reads the fee again inside the transaction, so nobody else's payment can come in between.

    SQLite ignores select_for_update. There, the IMMEDIATE transactions in the settings make writers queue.
    """
    return StudentFee.objects.select_for_update().get(pk=fee.pk)


@transaction.atomic
def assign_fee(
    structure: FeeStructure, students: Iterable[Student], *, due_date: datetime.date, by: User
) -> list[StudentFee]:
    """Returns the new fees. Students who already have this fee are left as they are."""
    structure = FeeStructure.objects.select_related("course").get(pk=structure.pk)
    students = list(students)
    if any(student.course_id != structure.course_id for student in students):
        raise FeeError(f"This fee is only for students of {structure.course}.", "student")
    have_it = set(structure.student_fees.values_list("student_id", flat=True))
    fees = StudentFee.objects.bulk_create(
        StudentFee(
            student=student, fee_structure=structure, total_amount=structure.amount, concession=ZERO,
            net_amount=structure.amount, due_date=due_date,
        )
        for student in students if student.pk not in have_it
    )
    if fees:
        record_audit(by, AuditLog.Action.FEE_ASSIGNED, structure, new={
            "students": len(fees), "amount": structure.amount, "due_date": due_date,
        })
    return fees


@transaction.atomic
def set_terms(
    fee: StudentFee,
    *,
    concession: Decimal,
    due_date: datetime.date | None,
    installments: list[tuple[Decimal, datetime.date]],
    reason: str,
    by: User,
) -> StudentFee:
    """Concession and due dates change together, so the instalments always add up to the net fee."""
    fee = locked(fee)
    account = describe_fee(fee)
    old = describe_terms(fee)
    check_paise(concession, "concession")
    if concession < 0:
        raise FeeError("Enter ₹0 or more.", "concession")
    if concession > fee.total_amount:
        raise FeeError(f"The fee is {rupees(fee.total_amount)}. Enter {rupees(fee.total_amount)} or less.", "concession")
    net = fee.total_amount - concession
    if net < account.paid:
        raise FeeError(
            f"The student has already paid {rupees(account.paid)}, so the concession can be "
            f"{rupees(fee.total_amount - account.paid)} or less.",
            "concession",
        )
    installments = sorted(installments, key=lambda part: part[1])
    check_installments(installments, net)
    concession_changed = concession != fee.concession
    if concession_changed and not reason.strip():
        raise FeeError("Write the reason for the concession.", "reason")

    fee.concession, fee.net_amount = concession, net
    fee.due_date = installments[-1][1] if installments else due_date
    fee.status = payment_status(net, account.paid)
    fee.save()
    fee.installments.all().delete()
    FeeInstallment.objects.bulk_create(
        FeeInstallment(student_fee=fee, number=number, amount=amount, due_date=due)
        for number, (amount, due) in enumerate(installments, start=1)
    )
    new = describe_terms(fee)
    if new != old:
        action = AuditLog.Action.CONCESSION_CHANGED if concession_changed else AuditLog.Action.DUE_DATES_CHANGED
        record_audit(by, action, fee, old=old, new=new, reason=reason.strip())
    return fee


def check_installments(installments: list[tuple[Decimal, datetime.date]], net: Decimal) -> None:
    if not installments:
        return
    for amount, _ in installments:
        check_paise(amount, "installments")
        if amount <= 0:
            raise FeeError("Each instalment has to be above ₹0.", "installments")
    total = sum((amount for amount, _ in installments), ZERO)
    if total != net:
        gap = f"{rupees(net - total)} is missing" if total < net else f"That is {rupees(total - net)} too much"
        raise FeeError(f"The instalments add up to {rupees(total)}, but the net fee is {rupees(net)}. {gap}.", "installments")


def describe_terms(fee: StudentFee) -> dict:
    """For the audit log."""
    parts = [(part.amount, part.due_date) for part in fee.installments.all()] or [(fee.net_amount, fee.due_date)]
    return {
        "concession": fee.concession.quantize(PAISA), "net": fee.net_amount.quantize(PAISA),
        "due": [(amount.quantize(PAISA), due_date) for amount, due_date in parts],
    }


def check_paise(amount: Decimal, field: str) -> None:
    if not is_whole_paise(amount):
        raise FeeError("Use at most 2 decimal places.", field)


@transaction.atomic
def record_payment(
    fee: StudentFee,
    *,
    amount: Decimal,
    mode: str,
    payment_date: datetime.date,
    by: User,
    reference: str = "",
    pending_seen: Decimal | None = None,
) -> FeePayment:
    """pending_seen is the balance on the page the Admin filled in. If it has moved, the same form was
    sent twice or somebody else took a payment, so this one is not saved."""
    fee = locked(fee)
    before = describe_fee(fee)
    pending = before.pending
    if pending_seen is not None and pending_seen != pending:
        raise FeeError(
            f"The pending balance changed while this page was open. It is now {rupees(pending)}. "
            "Check the payment history before you record this again."
        )
    if not pending:
        raise FeeError("This fee is already paid.")
    check_paise(amount, "amount")
    if amount <= 0:
        raise FeeError("Enter an amount above ₹0.", "amount")
    if amount > pending:
        raise FeeError(
            f"This payment is {rupees(amount - pending)} more than the pending {rupees(pending)}. "
            f"Enter {rupees(pending)} or less.",
            "amount",
        )
    if payment_date > timezone.localdate():
        raise FeeError("The payment date can't be in the future.", "payment_date")
    reference = reference.strip()
    if mode != FeePayment.Mode.CASH and not reference:
        raise FeeError("Enter the transaction reference for a UPI or bank payment.", "reference")

    payment = FeePayment(
        student_fee=fee, amount_paid=amount.quantize(PAISA), payment_date=payment_date, payment_mode=mode,
        transaction_reference=reference, receipt_number=next_receipt_number(), pending_after=pending - amount,
        installment_note=describe_covered(before, amount), recorded_by=by,
    )
    payment.full_clean()
    payment.save()
    fee.status = payment_status(fee.net_amount, before.paid + amount)
    fee.save(update_fields=["status"])
    record_audit(by, AuditLog.Action.PAYMENT_RECORDED, payment, new={
        "receipt": payment.receipt_number, "amount": payment.amount_paid, "mode": mode,
    })
    return payment


def next_receipt_number() -> str:
    """R2026-00001 and up, again from 1 each year. Payments are never deleted, so no number comes back."""
    prefix = f"R{timezone.localdate().year}-"
    last = FeePayment.objects.filter(receipt_number__startswith=prefix).order_by("-pk").first()
    number = int(last.receipt_number.removeprefix(prefix)) + 1 if last else 1
    return f"{prefix}{number:05}"


def describe_covered(before: Account, amount: Decimal) -> str:
    """Which instalments this payment goes to, such as: Rest of instalment 1 of 3, part of instalment 2 of 3."""
    pieces = []
    for part in before.installments:
        used = min(amount, part.pending)
        amount -= used
        if used:
            word = "part of " if used < part.pending else "rest of " if part.covered else ""
            pieces.append(f"{word}instalment {part.number} of {len(before.installments)}")
    text = ", ".join(pieces)
    return text[:1].upper() + text[1:]


# ---------- Fee structures ----------


def class_of(structure: FeeStructure):
    """The active students that a fee for the whole class is meant for."""
    return Student.objects.filter(
        course=structure.course, semester=structure.semester, academic_year=structure.academic_year,
        status=Status.ACTIVE,
    )


@transaction.atomic
def save_structure(structure: FeeStructure, *, by: User) -> FeeStructure:
    """Fees that are already assigned keep their own amount, because each one has a copy."""
    before = FeeStructure.objects.filter(pk=structure.pk).first()
    structure.save()
    old, new = before and describe_structure(before), describe_structure(structure)
    if new != old:
        record_audit(by, AuditLog.Action.FEE_STRUCTURE_CHANGED, structure, old=old, new=new)
    return structure


def describe_structure(structure: FeeStructure) -> dict:
    return {
        "course": str(structure.course), "academic_year": structure.academic_year, "semester": structure.semester,
        "fee_type": structure.fee_type, "amount": structure.amount.quantize(PAISA),
    }
