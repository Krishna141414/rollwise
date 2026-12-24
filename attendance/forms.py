from django import forms

from academics.forms import grouped_courses, semester_choices
from academics.models import Course, Subject
from core.forms import PlainErrors
from core.models import Status
from students.models import Student


class SessionForm(PlainErrors, forms.Form):
    MODES = [
        ("one", "One by one. Each student turns their head once"),
        ("group", "Group. Several faces at once, liveness not checked"),
    ]

    subject = forms.ModelChoiceField(Subject.objects.filter(status=Status.ACTIVE, course__status=Status.ACTIVE))
    section = forms.ChoiceField()
    mode = forms.ChoiceField(
        label="How to take attendance", choices=MODES, initial="one",
        widget=forms.RadioSelect(attrs={"class": "form-check-input"}),
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["subject"].choices = [("", "Choose a subject"), *grouped_subjects(self.fields["subject"].queryset)]
        sections = Student.objects.filter(status=Status.ACTIVE).values_list("section", flat=True)
        self.fields["section"].choices = [
            ("", "Choose a section"), *((name, name) for name in sections.distinct().order_by("section"))
        ]


def grouped_subjects(subjects) -> list:
    groups = {}
    for subject in subjects.select_related("course").order_by("course__course_name", "semester", "subject_code"):
        groups.setdefault(f"{subject.course}, semester {subject.semester}", []).append((subject.pk, str(subject)))
    return list(groups.items())


class ClassFilterForm(forms.Form):
    q = forms.CharField(
        label="Name or roll number", required=False, widget=forms.TextInput(attrs={"type": "search"})
    )
    course = forms.ModelChoiceField(Course.objects.all(), required=False)
    semester = forms.TypedChoiceField(coerce=int, empty_value=None, required=False)

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["course"].choices = [("", "All courses"), *grouped_courses(Course.objects.all())]
        self.fields["semester"].choices = semester_choices()


class FaceFilterForm(ClassFilterForm):
    status = forms.ChoiceField(
        label="Face", choices=[("", "All"), ("yes", "Registered"), ("no", "Not registered")], required=False
    )


class DayForm(forms.Form):
    date = forms.DateField(widget=forms.DateInput(format="%Y-%m-%d", attrs={"type": "date"}))
