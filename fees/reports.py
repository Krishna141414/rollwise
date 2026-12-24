from django import forms
from django.db.models import Q

from core.money import ZERO
from core.reports import Column, Figure, PeriodForm, Report, ReportFilterForm

from .models import FeePayment, StudentFee
from .services import add_up, every_account


def narrow(records, chosen: dict, fee: str = ""):
    """The filters that both reports have. `fee` is the way from the record to its student fee."""
    for name in ("course", "semester"):
        if chosen.get(name):
            records = records.filter(**{f"{fee}fee_structure__{name}": chosen[name]})
    if text := chosen.get("q"):
        records = records.filter(
            Q(**{f"{fee}student__user__name__icontains": text}) | Q(**{f"{fee}student__roll_number__icontains": text})
        )
    return records


class CollectionForm(PeriodForm, ReportFilterForm):
    mode = forms.ChoiceField(label="Paid by", choices=[("", "Any way"), *FeePayment.Mode.choices], required=False)

    field_order = ["q", "date_from", "date_to", "course", "semester", "mode"]


class CollectionReport(Report):
    url_name = "report_collection"
    title = "Fee collection report"
    note = "Every payment by its payment date, the oldest first."
    empty = "No payments yet", "Each recorded payment appears here with its receipt number."
    form_class = CollectionForm
    columns = [
        Column("Student", width=2.2, on_phone=True), Column("Roll number", width=1.2, under="{}"),
        Column("Date", "date", 1.2), Column("Receipt", width=1.3, under="{}"), Column("Fee", width=1.6),
        Column("Course", width=2.1, under="{}"), Column("Semester", "whole", 1, under="semester {}"),
        Column("Paid by", width=0.9), Column("Reference", width=1.8, under="{}"),
        Column("Amount", "money", 1.5, on_phone=True),
    ]

    def load(self, chosen):
        payments = narrow(FeePayment.objects.all(), chosen, "student_fee__")
        for name, lookup in (("date_from", "payment_date__gte"), ("date_to", "payment_date__lte"), ("mode", "payment_mode")):
            if chosen.get(name):
                payments = payments.filter(**{lookup: chosen[name]})
        payments = list(
            payments.select_related("student_fee__student__user", "student_fee__fee_structure__course")
            .order_by("payment_date", "pk")
        )
        rows = [
            [fee.student.user.name, fee.student.roll_number, payment.payment_date, payment.receipt_number,
             fee.fee_structure.fee_type, fee.fee_structure.course.course_name, fee.fee_structure.semester,
             payment.payment_mode, payment.transaction_reference or None, payment.amount_paid]
            for payment in payments for fee in [payment.student_fee]
        ]
        collected = sum((payment.amount_paid for payment in payments), ZERO)
        figures = [Figure("Collected", collected, "money"), Figure("Payments", len(rows))]
        for mode in FeePayment.Mode:
            paid = sum((payment.amount_paid for payment in payments if payment.payment_mode == mode), ZERO)
            figures.append(Figure(mode.label, paid, "money"))
        return rows, figures, ["Total", *[None] * 8, collected]


class PendingForm(ReportFilterForm):
    show = forms.ChoiceField(
        label="Show", choices=[("", "All pending"), ("overdue", "Overdue only"), ("coming", "Not due yet")], required=False
    )


class PendingReport(Report):
    url_name = "report_pending"
    title = "Pending fees report"
    note = "Every fee that is not fully paid, as it stands today. A student with two unpaid fees has two rows."
    empty = "Nothing is pending yet", "Fees that are assigned and not fully paid appear here."
    form_class = PendingForm
    columns = [
        Column("Student", width=2.2, on_phone=True), Column("Roll number", width=1.2, under="{}"),
        Column("Fee", width=1.6), Column("Course", width=2.1, under="{}"),
        Column("Semester", "whole", 1, under="semester {}"), Column("Net fee", "money", 1.4),
        Column("Paid", "money", 1.4), Column("Pending", "money", 1.4, on_phone=True), Column("Overdue", "money", 1.4),
        Column("Next due", "date", 1.2), Column("Status", "status", 0.9),
    ]

    def load(self, chosen):
        unpaid = narrow(StudentFee.objects.exclude(status=StudentFee.PaymentStatus.PAID), chosen)
        fees = every_account(
            unpaid.select_related("student__user", "fee_structure__course")
            .order_by("student__roll_number", "fee_structure__semester", "fee_structure__fee_type", "pk")
        )
        if show := chosen.get("show"):
            fees = [fee for fee in fees if fee.account.is_overdue == (show == "overdue")]
        rows = [
            [fee.student.user.name, fee.student.roll_number, fee.fee_structure.fee_type,
             fee.fee_structure.course.course_name, fee.fee_structure.semester, account.net, account.paid, account.pending,
             account.overdue, account.next_due.due_date, account.status.label]
            for fee in fees for account in [fee.account]
        ]
        totals = add_up(fees)
        figures = [
            Figure("Pending", totals.pending, "money"), Figure("Overdue", totals.overdue, "money"),
            Figure("Unpaid fees", len(rows)), Figure("Students", len({fee.student_id for fee in fees})),
        ]
        return rows, figures, [
            "Total", None, None, None, None, totals.net, totals.paid, totals.pending, totals.overdue, None, None,
        ]
