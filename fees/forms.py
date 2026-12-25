import re

from django import forms
from django.core.exceptions import ValidationError
from django.utils import timezone

from academics.forms import AcademicYearField, grouped_courses, name_is_taken
from academics.models import Course
from attendance.forms import ClassFilterForm
from core.forms import PlainErrors, printed_text
from core.models import Status
from core.money import rupees
from students.models import Student

from .models import FeePayment, FeeStructure

MAX_INSTALLMENTS = 12


class RupeeField(forms.DecimalField):
    """Takes 1,25,000 and ₹ signs too. A plain text input, because a number input changes when it is scrolled."""

    default_error_messages = {
        "invalid": "Enter an amount in rupees, such as 12,500 or 12,500.50.",
        "max_decimal_places": "Use at most 2 decimal places.",
        "max_digits": "This amount is too large.",
        "max_whole_digits": "This amount is too large.",
    }

    def __init__(self, **kwargs):
        widget = forms.TextInput(attrs={"inputmode": "decimal", "autocomplete": "off", "class": "money-input"})
        super().__init__(**{"max_digits": 10, "decimal_places": 2, "widget": widget} | kwargs)

    def to_python(self, value):
        if isinstance(value, str):
            value = re.sub(r"[₹,\s]", "", value)
            if value and not re.fullmatch(r"-?(\d+\.?\d*|\.\d+)", value, re.ASCII):  # 1e5 and NaN are numbers too
                raise ValidationError(self.error_messages["invalid"], code="invalid")
        return super().to_python(value)


def date_input() -> forms.DateInput:
    return forms.DateInput(format="%Y-%m-%d", attrs={"type": "date"})


class StructureForm(PlainErrors, forms.ModelForm):
    academic_year = AcademicYearField()
    semester = forms.IntegerField(min_value=1)
    amount = RupeeField(label="Amount in rupees")

    class Meta:
        model = FeeStructure
        fields = ["fee_type", "amount", "course", "semester", "academic_year"]
        labels = {"fee_type": "Fee type"}
        help_texts = {"fee_type": "Such as Tuition fee or Examination fee. It is printed on the receipt."}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.is_assigned = bool(self.instance.pk) and self.instance.student_fees.exists()
        courses = Course.objects.filter(status=Status.ACTIVE)
        if self.instance.pk:
            courses |= Course.objects.filter(pk=self.instance.course_id)
        self.fields["course"].queryset = courses
        self.fields["course"].choices = [("", "Choose a course"), *grouped_courses(courses)]
        if self.is_assigned:  # receipts and balances already name these
            for name in ("fee_type", "course", "semester", "academic_year"):
                self.fields[name].disabled = True

    def clean_fee_type(self):
        return printed_text(self, "fee_type", "fee type")

    def clean_amount(self):
        amount = self.cleaned_data["amount"]
        if amount <= 0:
            raise ValidationError("Enter an amount above ₹0.")
        return amount

    def clean(self):
        super().clean()
        course, semester = self.cleaned_data.get("course"), self.cleaned_data.get("semester")
        year, fee_type = self.cleaned_data.get("academic_year"), self.cleaned_data.get("fee_type")
        if course and semester and course.semester_problem(semester):
            self.add_error("semester", course.semester_problem(semester))
        elif course and semester and year and fee_type and name_is_taken(
            FeeStructure.objects, self, course=course, semester=semester, academic_year=year, fee_type__iexact=fee_type
        ):
            self.add_error("fee_type", f"{course}, semester {semester} already has a {fee_type} for {year}.")


class AssignForm(PlainErrors, forms.Form):
    WHO = [("class", "Everyone in this course, semester and year"), ("student", "One student")]

    structure = forms.ModelChoiceField(FeeStructure.objects.all(), label="Fee")
    who = forms.ChoiceField(
        label="Assign to", choices=WHO, initial="class",
        widget=forms.RadioSelect(attrs={"class": "form-check-input"}),
        error_messages=dict.fromkeys(("required", "invalid_choice"), "Choose who gets this fee."),
    )
    roll_number = forms.CharField(
        label="Roll number", max_length=30, required=False, widget=forms.TextInput(attrs={"autocomplete": "off"})
    )
    due_date = forms.DateField(
        label="Due date", widget=date_input(),
        help_text="Instalments can be set for each student afterwards.",
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["structure"].choices = [("", "Choose a fee"), *grouped_structures()]

    def clean(self):
        super().clean()
        if self.cleaned_data.get("who") != "student":
            return
        roll_number = self.cleaned_data.get("roll_number", "")
        if not roll_number:
            self.add_error("roll_number", "Enter the roll number.")
            return
        student = Student.objects.filter(roll_number__iexact=roll_number).select_related("user").first()
        if not student:
            self.add_error("roll_number", f"No student has the roll number {roll_number}.")
        elif student.status != Status.ACTIVE:
            self.add_error("roll_number", f"{student.user.name} is inactive. Activate them first.")
        self.cleaned_data["student"] = student


def grouped_structures() -> list:
    groups = {}
    structures = FeeStructure.objects.select_related("course").order_by(
        "-academic_year", "course__course_name", "semester", "fee_type"
    )
    for structure in structures:
        group = f"{structure.course}, semester {structure.semester}, {structure.academic_year}"
        groups.setdefault(group, []).append((structure.pk, f"{structure.fee_type}, {rupees(structure.amount)}"))
    return list(groups.items())


class PaymentForm(PlainErrors, forms.Form):
    amount = RupeeField(label="Amount in rupees")
    payment_date = forms.DateField(label="Payment date", initial=timezone.localdate, widget=date_input())
    mode = forms.ChoiceField(
        label="Paid by", choices=FeePayment.Mode, initial=FeePayment.Mode.CASH,
        widget=forms.RadioSelect(attrs={"class": "form-check-input"}),
        error_messages=dict.fromkeys(("required", "invalid_choice"), "Choose how it was paid."),
    )
    reference = forms.CharField(
        label="Transaction reference", max_length=100, required=False,
        widget=forms.TextInput(attrs={"autocomplete": "off"}), help_text="Needed for UPI and bank payments.",
    )
    # The balance on the page when it was opened, so a form that is sent twice is noticed.
    pending_seen = forms.DecimalField(
        widget=forms.HiddenInput,
        error_messages=dict.fromkeys(("required", "invalid"), "Load the page again, then record the payment."),
    )

    def clean_reference(self):
        return printed_text(self, "reference", "reference")


class TermsForm(PlainErrors, forms.Form):
    PLANS = [("one", "All of it by one date"), ("parts", "In instalments")]

    concession = RupeeField(label="Concession in rupees", help_text="0 for no concession.")
    reason = forms.CharField(
        label="Reason", max_length=200, required=False, help_text="Needed when the concession changes. Kept in the audit log."
    )
    plan = forms.ChoiceField(
        label="How it is paid", choices=PLANS, widget=forms.RadioSelect(attrs={"class": "form-check-input"}),
        error_messages=dict.fromkeys(("required", "invalid_choice"), "Choose how it is paid."),
    )
    due_date = forms.DateField(label="Due date", required=False, widget=date_input())

    def clean(self):
        super().clean()
        if self.cleaned_data.get("plan") == "one" and not self.cleaned_data.get("due_date") and "due_date" not in self.errors:
            self.add_error("due_date", "Enter the due date.")


class InstallmentForm(PlainErrors, forms.Form):
    amount = RupeeField(label="Amount", required=False)
    due_date = forms.DateField(label="Due date", required=False, widget=date_input())

    def clean(self):
        """An empty row is left out, but half a row is a mistake."""
        super().clean()
        amount, due_date = self.cleaned_data.get("amount"), self.cleaned_data.get("due_date")
        if amount is None and due_date and "amount" not in self.errors:
            self.add_error("amount", "Enter the amount.")
        if amount is not None and not due_date and "due_date" not in self.errors:
            self.add_error("due_date", "Enter the due date.")


class BaseInstallments(forms.BaseFormSet):
    def parts(self) -> list:
        return [
            (form.cleaned_data["amount"], form.cleaned_data["due_date"])
            for form in self.forms if form.cleaned_data.get("due_date")
        ]


InstallmentFormSet = forms.formset_factory(
    InstallmentForm, formset=BaseInstallments, extra=2, max_num=MAX_INSTALLMENTS, absolute_max=MAX_INSTALLMENTS + 1,
    validate_max=True,
)


class FeeFilterForm(ClassFilterForm):
    status = forms.CharField(required=False, widget=forms.HiddenInput)  # chosen with the links above the list


class PaymentFilterForm(forms.Form):
    q = forms.CharField(
        label="Name, roll number, receipt or reference", required=False,
        widget=forms.TextInput(attrs={"type": "search"}),
    )
    mode = forms.ChoiceField(label="Paid by", choices=[("", "Any way"), *FeePayment.Mode.choices], required=False)
