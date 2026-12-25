import re

from django import forms
from django.core.exceptions import ValidationError
from django.core.validators import RegexValidator

from academics.forms import AcademicYearField, grouped_courses, semester_choices
from academics.models import Course
from accounts.models import User
from accounts.services import email_is_taken
from core.forms import ExcelUploadForm, PlainErrors, RefusesOldPage, printed_text
from core.models import Status


def open_courses():
    """The courses that take new students."""
    return Course.objects.filter(status=Status.ACTIVE, department__status=Status.ACTIVE)


def taken(text: str) -> str:
    return f"{text} is already used."


class StudentDetailsForm(PlainErrors, forms.Form):
    """The checks that need no database, so the Excel import can run them on every row."""

    roll_number = forms.CharField(
        max_length=30,
        validators=[
            RegexValidator(r"^[A-Za-z0-9][A-Za-z0-9/-]*$", "Use only letters, numbers, - and /, without spaces.")
        ],
        help_text="This is also the username.",
    )
    name = forms.CharField(max_length=150)
    email = forms.EmailField(max_length=254)
    semester = forms.IntegerField(min_value=1)
    section = forms.CharField(
        max_length=10, validators=[RegexValidator(r"^[A-Za-z0-9-]+$", "Use only letters, numbers and -.")]
    )

    def clean_roll_number(self):
        return self.cleaned_data["roll_number"].upper()

    def clean_name(self):
        return printed_text(self, "name")

    def clean_email(self):
        return self.cleaned_data["email"].lower()

    def clean_section(self):
        return self.cleaned_data["section"].upper()


class YearsForm(PlainErrors, forms.Form):
    academic_year = AcademicYearField()
    admission_year = forms.IntegerField(min_value=2000, help_text="The year the student joined.")

    def clean(self):
        super().clean()
        academic_year, admission_year = self.cleaned_data.get("academic_year"), self.cleaned_data.get("admission_year")
        if academic_year and admission_year and admission_year > int(academic_year[:4]):
            self.add_error("admission_year", f"This is after the academic year {academic_year}.")
        return self.cleaned_data


class ContactForm(PlainErrors, forms.Form):
    """The only details that a student can change."""

    mobile = forms.CharField(
        max_length=20, required=False, widget=forms.TextInput(attrs={"type": "tel", "autocomplete": "tel"})
    )
    email = forms.EmailField(max_length=254, widget=forms.EmailInput(attrs={"autocomplete": "email"}))

    def __init__(self, *args, user: User | None = None, **kwargs):
        super().__init__(*args, **kwargs)
        self.user = user

    def clean_mobile(self):
        mobile = re.sub(r"[\s-]", "", self.cleaned_data["mobile"])
        if mobile and not re.fullmatch(r"\d{10}|\+\d{11,14}", mobile):
            raise ValidationError("Enter a 10-digit mobile number, or start with the country code, such as +91.")
        return mobile

    def clean_email(self):
        email = self.cleaned_data["email"].lower()
        if email_is_taken(email, apart_from=self.user):
            raise ValidationError(taken(email))
        return email


class StudentForm(RefusesOldPage, ContactForm, StudentDetailsForm, YearsForm):
    """Adds a student, or edits one when it gets the user of an existing student."""

    noun = "student"
    course = forms.ModelChoiceField(Course.objects.none())
    field_order = [
        "roll_number", "name", "email", "mobile", "course", "semester", "section", "academic_year", "admission_year",
    ]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        courses = open_courses()
        if self.user:
            courses |= Course.objects.filter(pk=self.user.student.course_id)
        self.fields["course"].queryset = courses
        self.fields["course"].choices = [("", "Choose a course"), *grouped_courses(courses)]
        for name in ("mobile", "email"):  # these are the student's, so the Admin's browser must not fill them in
            self.fields[name].widget.attrs["autocomplete"] = "off"

    def clean_roll_number(self):
        roll_number = super().clean_roll_number()
        others = User.objects.filter(username__iexact=roll_number)
        if (others.exclude(pk=self.user.pk) if self.user else others).exists():
            raise ValidationError(taken(f"Roll number {roll_number}"))
        return roll_number

    def clean(self):
        super().clean()
        course, semester = self.cleaned_data.get("course"), self.cleaned_data.get("semester")
        if course and semester and course.semester_problem(semester):
            self.add_error("semester", course.semester_problem(semester))


class StudentImportForm(ExcelUploadForm, YearsForm):
    field_order = ["academic_year", "admission_year", "file"]

    def courses(self):
        """Shown on the page, because the names in the file have to match these."""
        return grouped_courses(open_courses())


class StudentFilterForm(forms.Form):
    q = forms.CharField(
        label="Name, roll number or course", required=False, widget=forms.TextInput(attrs={"type": "search"})
    )
    course = forms.ModelChoiceField(Course.objects.all(), required=False)
    semester = forms.TypedChoiceField(coerce=int, empty_value=None, required=False)
    status = forms.ChoiceField(choices=[("", "Any status"), *Status.choices], required=False)

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["course"].choices = [("", "All courses"), *grouped_courses(Course.objects.all())]
        self.fields["semester"].choices = semester_choices()
