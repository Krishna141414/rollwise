import io
from urllib.parse import urlencode

from django.contrib import messages
from django.db.models import Count, Q
from django.http import FileResponse
from django.shortcuts import get_object_or_404, redirect
from django.urls import reverse
from django.utils.decorators import method_decorator
from django.utils.functional import cached_property
from django.views import View
from django.views.decorators.cache import never_cache
from django.views.generic import CreateView, DetailView, FormView, ListView, TemplateView, UpdateView

from academics.forms import SubjectFilterForm
from accounts.mixins import AdminRequiredMixin, StudentRequiredMixin
from core.money import ZERO

from .forms import (
    AssignForm, FeeFilterForm, InstallmentFormSet, PaymentFilterForm, PaymentForm, StructureForm, TermsForm,
)
from .models import FeePayment, FeeStructure, StudentFee
from .receipt import build_receipt
from .services import (
    FeeError, assign_fee, class_of, describe_fee, fees_of_student, fees_with_details, overdue_fees, record_payment,
    save_structure, set_terms, with_accounts,
)

OVERDUE = "Overdue"


def payments_with_details():
    return FeePayment.objects.select_related(
        "student_fee__student__user", "student_fee__fee_structure__course", "recorded_by"
    ).order_by("-payment_date", "-pk")


# ---------- Student fees ----------


class FeeListView(AdminRequiredMixin, ListView):
    template_name = "fees/list.html"
    paginate_by = 25

    def get_queryset(self):
        self.filters = FeeFilterForm(self.request.GET)
        self.filters.is_valid()  # a filter that makes no sense is left out
        chosen = {name: value for name, value in self.filters.cleaned_data.items() if value}
        text, self.status = chosen.pop("q", ""), chosen.pop("status", "")
        fees = StudentFee.objects.filter(**{f"fee_structure__{name}": value for name, value in chosen.items()})
        if text:
            fees = fees.filter(Q(student__user__name__icontains=text) | Q(student__roll_number__icontains=text))
        self.is_filtered = bool(chosen or text)
        overdue = overdue_fees(fees)
        counts = dict(fees.values_list("status").annotate(Count("pk")))
        self.statuses = [
            {"name": "All", "value": "", "count": sum(counts.values())},
            *({"name": name, "value": name, "count": counts.get(name, 0)} for name in ("Paid", "Partial", "Pending")),
            {"name": OVERDUE, "value": OVERDUE, "count": len(overdue)},
        ]
        if self.status == OVERDUE:
            fees = fees.filter(pk__in=overdue)
        elif self.status in StudentFee.PaymentStatus.values:
            fees = fees.filter(status=self.status)
        else:
            self.status = ""
        # The fee id last, so a page never shows one fee twice.
        return fees_with_details(fees).order_by(
            "student__roll_number", "-fee_structure__academic_year", "-fee_structure__semester",
            "fee_structure__fee_type", "pk",
        )

    def get_context_data(self, **kwargs):
        context = super().get_context_data(
            filters=self.filters, is_filtered=self.is_filtered or bool(self.status), statuses=self.statuses,
            status=self.status, **kwargs,
        )
        context["page_obj"].object_list = with_accounts(context["page_obj"].object_list)
        return context


class FeeDetailView(AdminRequiredMixin, DetailView):
    template_name = "fees/detail.html"
    context_object_name = "fee"

    def get_queryset(self):
        return fees_with_details()

    def get_context_data(self, **kwargs):
        payments = list(payments_with_details().filter(student_fee=self.object))
        new = self.request.GET.get("paid")
        return super().get_context_data(
            account=describe_fee(self.object), payments=payments,
            new_payment=next((payment for payment in payments if str(payment.pk) == new), None), **kwargs,
        )


class FeeFormView(AdminRequiredMixin, FormView):
    """A form about one fee, with the balance beside it."""

    @cached_property
    def fee(self) -> StudentFee:
        return get_object_or_404(fees_with_details(), pk=self.kwargs["pk"])

    def get_context_data(self, **kwargs):
        return super().get_context_data(fee=self.fee, account=describe_fee(self.fee), **kwargs)


@method_decorator(never_cache, name="dispatch")  # Back must not show an old balance
class PayView(FeeFormView):
    form_class = PaymentForm
    template_name = "fees/pay.html"

    def get(self, request, *args, **kwargs):
        if not describe_fee(self.fee).pending:
            return redirect("fee_detail", pk=self.fee.pk)
        return super().get(request, *args, **kwargs)

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        # Always the balance shown on this page, also after a refused form.
        context["pending_now"] = str(context["account"].pending)
        return context

    def form_valid(self, form):
        try:
            payment = record_payment(self.fee, by=self.request.user, **form.cleaned_data)
        except FeeError as error:
            del self.fee  # somebody else may have changed it
            form.add_error(error.field, str(error))
            return self.form_invalid(form)
        return redirect(reverse("fee_detail", args=[self.fee.pk]) + "?" + urlencode({"paid": payment.pk}))


class TermsView(FeeFormView):
    form_class = TermsForm
    template_name = "fees/terms.html"

    def get_initial(self):
        return {
            "concession": self.fee.concession, "due_date": self.fee.due_date,
            "plan": "parts" if self.fee.installments.all() else "one",
        }

    def get_context_data(self, **kwargs):
        if "rows" not in kwargs:
            kwargs["rows"] = InstallmentFormSet(initial=[
                {"amount": part.amount, "due_date": part.due_date} for part in self.fee.installments.all()
            ])
        return super().get_context_data(**kwargs)

    def post(self, request, *args, **kwargs):
        form, rows = self.get_form(), InstallmentFormSet(request.POST)
        in_parts = request.POST.get("plan") == "parts"
        form_is_right = form.is_valid()
        if in_parts and not rows.is_valid():
            for error in rows.non_form_errors():
                form.add_error(None, f"Use at most {rows.max_num} instalments.")
        elif form_is_right and in_parts and not rows.parts():
            form.add_error(None, "Add at least one instalment.")
        elif form_is_right:
            try:
                set_terms(
                    self.fee, concession=form.cleaned_data["concession"], due_date=form.cleaned_data["due_date"],
                    installments=rows.parts() if in_parts else [], reason=form.cleaned_data["reason"], by=request.user,
                )
            except FeeError as error:
                form.add_error(None if error.field == "installments" else error.field, str(error))
            else:
                messages.success(request, "Concession and due dates saved.")
                return redirect("fee_detail", pk=self.fee.pk)
        return self.render_to_response(self.get_context_data(form=form, rows=rows))


# ---------- Fee structures and assigning ----------


class StructureListView(AdminRequiredMixin, ListView):
    template_name = "fees/structures.html"
    paginate_by = 25

    def get_queryset(self):
        self.filters = SubjectFilterForm(self.request.GET)
        self.filters.fields["q"].label = "Fee type"
        self.filters.is_valid()  # a filter that makes no sense is left out
        chosen = {name: value for name, value in self.filters.cleaned_data.items() if value}
        text = chosen.pop("q", "")
        structures = FeeStructure.objects.filter(**chosen)
        if text:
            structures = structures.filter(fee_type__icontains=text)
        return structures.select_related("course").annotate(student_count=Count("student_fees")).order_by(
            "-academic_year", "course__course_name", "semester", "fee_type"
        )

    def get_context_data(self, **kwargs):
        return super().get_context_data(
            filters=self.filters, is_filtered=any(self.filters.cleaned_data.values()), **kwargs
        )


class StructureFormMixin(AdminRequiredMixin):
    model = FeeStructure
    form_class = StructureForm
    template_name = "fees/structure_form.html"
    context_object_name = "saved"

    def form_valid(self, form):
        save_structure(form.instance, by=self.request.user)
        messages.success(self.request, self.message)
        return redirect("fee_structures")


class StructureAddView(StructureFormMixin, CreateView):
    message = "Fee structure added."


class StructureEditView(StructureFormMixin, UpdateView):
    message = "Fee structure saved."


class AssignView(AdminRequiredMixin, FormView):
    form_class = AssignForm
    template_name = "fees/assign.html"

    def get_initial(self):
        return super().get_initial() | {"structure": self.request.GET.get("structure")}

    def form_valid(self, form):
        structure, one = form.cleaned_data["structure"], form.cleaned_data.get("student")
        students = [one] if one else list(class_of(structure))
        try:
            fees = assign_fee(structure, students, due_date=form.cleaned_data["due_date"], by=self.request.user)
        except FeeError as error:
            form.add_error("roll_number", str(error))
            return self.form_invalid(form)
        if fees and one:
            messages.success(self.request, f"{structure.fee_type} assigned to {one.user.name}.")
            return redirect("fee_detail", pk=fees[0].pk)
        if fees:
            had_it = len(students) - len(fees)
            messages.success(
                self.request, f"Assigned to {len(fees)} student{'s' if len(fees) > 1 else ''}."
                + (f" {had_it} already had it." if had_it else ""),
            )
            return redirect("fees")
        if one:
            form.add_error("roll_number", f"{one.user.name} already has this fee.")
        elif students:
            form.add_error("structure", "Everyone in this class already has it.")
        else:
            form.add_error("structure", "There are no active students in this course, semester and year.")
        return self.form_invalid(form)


# ---------- Payments and receipts ----------


class PaymentListView(AdminRequiredMixin, ListView):
    template_name = "fees/payments.html"
    paginate_by = 25

    def get_queryset(self):
        self.filters = PaymentFilterForm(self.request.GET)
        self.filters.is_valid()  # a filter that makes no sense is left out
        text, mode = self.filters.cleaned_data.get("q"), self.filters.cleaned_data.get("mode")
        payments = payments_with_details()
        if text:
            payments = payments.filter(
                Q(student_fee__student__user__name__icontains=text)
                | Q(student_fee__student__roll_number__icontains=text)
                | Q(receipt_number__icontains=text) | Q(transaction_reference__icontains=text)
            )
        return payments.filter(payment_mode=mode) if mode else payments

    def get_context_data(self, **kwargs):
        return super().get_context_data(
            filters=self.filters, is_filtered=any(self.filters.cleaned_data.values()), **kwargs
        )


def send_receipt(payment: FeePayment, *, download: bool) -> FileResponse:
    return FileResponse(
        io.BytesIO(build_receipt(payment)), content_type="application/pdf", as_attachment=download,
        filename=f"receipt-{payment.receipt_number}.pdf",
    )


@method_decorator(never_cache, name="dispatch")
class ReceiptView(AdminRequiredMixin, View):
    def get(self, request, pk):
        return send_receipt(get_object_or_404(payments_with_details(), pk=pk), download=False)


@method_decorator(never_cache, name="dispatch")
class MyReceiptView(StudentRequiredMixin, View):
    def get(self, request, pk):
        own = payments_with_details().filter(student_fee__student=request.user.student)
        return send_receipt(get_object_or_404(own, pk=pk), download=True)


class MyFeesView(StudentRequiredMixin, TemplateView):
    template_name = "fees/mine.html"

    def get_context_data(self, **kwargs):
        student = self.request.user.student
        fees = fees_of_student(student)
        due = [fee.account.next_due for fee in fees if fee.account.next_due]
        return super().get_context_data(
            fees=fees, payments=payments_with_details().filter(student_fee__student=student),
            total=sum((fee.total_amount for fee in fees), ZERO),
            concession=sum((fee.concession for fee in fees), ZERO),
            paid=sum((fee.account.paid for fee in fees), ZERO),
            pending=sum((fee.account.pending for fee in fees), ZERO),
            overdue=sum((fee.account.overdue for fee in fees), ZERO),
            next_due=min(due, key=lambda part: part.due_date, default=None), **kwargs,
        )
