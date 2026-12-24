import re
from math import ceil

from django import forms
from django.core.exceptions import ValidationError
from django.db.models import Max
from django.utils import timezone

from core.forms import PlainErrors
from core.models import Status

from .models import Course, Department, Subject


def current_academic_year() -> str:
    """Runs from June to May, so May 2027 still belongs to 2026-27."""
    today = timezone.localdate()
    start = today.year if today.month >= 6 else today.year - 1
    return f"{start}-{(start + 1) % 100:02}"


class AcademicYearField(forms.CharField):
    def __init__(self, **kwargs):
        super().__init__(**{"initial": current_academic_year, "help_text": "Like 2026-27."} | kwargs)

    def clean(self, value):
        text = super().clean(value)
        match = re.fullmatch(r"(20\d\d)-(\d\d)", text)
        if text and not (match and (int(match[1]) + 1) % 100 == int(match[2])):
            raise ValidationError("Write the academic year like 2026-27.")
        return text


def grouped_courses(courses) -> list:
    """Choices for a select, with the courses of each department together."""
    groups = {}
    for course in courses.select_related("department").order_by("department__department_name", "course_name"):
        groups.setdefault(course.department.department_name, []).append((course.pk, course.course_name))
    return list(groups.items())


def name_is_taken(records, form, **names) -> bool:
    return records.filter(**names).exclude(pk=form.instance.pk).exists()


class DepartmentForm(PlainErrors, forms.ModelForm):
    class Meta:
        model = Department
        fields = ["department_name", "description"]
        labels = {"department_name": "Department name"}
        widgets = {"description": forms.Textarea(attrs={"rows": 3})}

    def clean_department_name(self):
        name = " ".join(self.cleaned_data["department_name"].split())
        if name_is_taken(Department.objects, self, department_name__iexact=name):
            raise ValidationError(f"{name} already exists.")
        return name


class CourseForm(PlainErrors, forms.ModelForm):
    duration = forms.IntegerField(label="Duration in years", min_value=1, max_value=10)
    total_semesters = forms.IntegerField(label="Number of semesters", min_value=1, max_value=20)

    class Meta:
        model = Course
        fields = ["department", "course_name", "duration", "total_semesters"]
        labels = {"course_name": "Course name"}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        departments = Department.objects.filter(status=Status.ACTIVE)
        if self.instance.pk:
            departments |= Department.objects.filter(pk=self.instance.department_id)
        self.fields["department"].queryset = departments.order_by("department_name")
        self.fields["department"].empty_label = "Choose a department"

    def clean_course_name(self):
        return " ".join(self.cleaned_data["course_name"].split())

    def clean_department(self):
        department = self.cleaned_data["department"]
        if self.instance.pk and department.pk != self.instance.department_id and self.instance.students.exists():
            raise ValidationError("This course has students, so its department can't change.")
        return department

    def clean_total_semesters(self):
        """A course can't become shorter than what is already in it."""
        total = self.cleaned_data["total_semesters"]
        if self.instance.pk:
            for records, word in ((self.instance.students, "students"), (self.instance.subjects, "subjects")):
                highest = records.aggregate(Max("semester"))["semester__max"] or 0
                if highest > total:
                    raise ValidationError(f"This course has {word} in semester {highest}. Enter {highest} or more.")
        return total

    def clean(self):
        super().clean()
        department, name = self.cleaned_data.get("department"), self.cleaned_data.get("course_name")
        if department and name and name_is_taken(
            Course.objects, self, department=department, course_name__iexact=name
        ):
            self.add_error("course_name", f"{department} already has {name}.")


class SubjectForm(PlainErrors, forms.ModelForm):
    semester = forms.IntegerField(min_value=1)
    credits = forms.DecimalField(min_value=0, max_value=20, max_digits=3, decimal_places=1)
    maximum_marks = forms.IntegerField(label="Maximum marks", min_value=1, max_value=1000, initial=100)
    pass_marks = forms.IntegerField(label="Pass marks", min_value=0, max_value=1000, initial=40)

    class Meta:
        model = Subject
        fields = ["course", "semester", "subject_code", "subject_name", "credits", "maximum_marks", "pass_marks"]
        labels = {"subject_code": "Subject code", "subject_name": "Subject name"}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        courses = Course.objects.filter(status=Status.ACTIVE)
        if self.instance.pk:
            courses |= Course.objects.filter(pk=self.instance.course_id)
        self.fields["course"].queryset = courses
        self.fields["course"].choices = [("", "Choose a course"), *grouped_courses(courses)]

    def clean_subject_code(self):
        return "".join(self.cleaned_data["subject_code"].split()).upper()

    def clean_subject_name(self):
        return " ".join(self.cleaned_data["subject_name"].split())

    def clean_maximum_marks(self):
        """Saved marks can't end up above the maximum."""
        maximum = self.cleaned_data["maximum_marks"]
        highest = self.instance.results.aggregate(Max("total_marks"))["total_marks__max"] if self.instance.pk else None
        if highest is not None and highest > maximum:
            raise ValidationError(f"A student has {highest.normalize():f} marks. Enter {ceil(highest)} or more.")
        return maximum

    def clean(self):
        super().clean()
        course, code = self.cleaned_data.get("course"), self.cleaned_data.get("subject_code")
        if course and code and name_is_taken(Subject.objects, self, course=course, subject_code__iexact=code):
            self.add_error("subject_code", f"{course} already has a subject with the code {code}.")
        maximum, pass_marks = self.cleaned_data.get("maximum_marks"), self.cleaned_data.get("pass_marks")
        if maximum is not None and pass_marks is not None and pass_marks > maximum:
            self.add_error("pass_marks", "Pass marks can't be more than the maximum marks.")
        self.check_used_subject()

    def check_used_subject(self):
        """Attendance and results belong to the class that took the subject, so that can't change under them."""
        if not self.instance.pk or not (
            self.instance.attendance_sessions.exists() or self.instance.results.exists()
        ):
            return
        for name in ("course", "semester"):
            if name in self.changed_data and name in self.cleaned_data:
                self.add_error(name, f"This subject has attendance or results, so its {name} can't change.")

    def leaves_old_results(self) -> bool:
        """Saved results are only worked out again on the grade rules page, where the Admin sees what changes."""
        return bool(
            {"maximum_marks", "pass_marks", "credits"} & set(self.changed_data) and self.instance.results.exists()
        )


class SubjectFilterForm(forms.Form):
    q = forms.CharField(
        label="Code or name", required=False, widget=forms.TextInput(attrs={"type": "search"})
    )
    course = forms.ModelChoiceField(Course.objects.all(), required=False)
    semester = forms.TypedChoiceField(coerce=int, empty_value=None, required=False)

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["course"].choices = [("", "All courses"), *grouped_courses(Course.objects.all())]
        self.fields["semester"].choices = semester_choices()


def semester_choices() -> list:
    highest = Course.objects.aggregate(Max("total_semesters"))["total_semesters__max"] or 0
    return [("", "All semesters"), *((number, f"Semester {number}") for number in range(1, highest + 1))]
