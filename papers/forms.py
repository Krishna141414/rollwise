from django import forms
from django.core.exceptions import ValidationError

from academics.forms import SubjectFilterForm
from academics.models import Subject
from attendance.forms import grouped_subjects
from core import pdf
from core.forms import PlainErrors, RefusesOldPage
from core.models import Status
from fees.forms import date_input

from .models import Question, QuestionPaper
from .paper_generator import LEVELS
from .services import MOST_SKIPPED

MAX_SECTIONS = 6
MAX_IN_SECTION = 50
MAX_QUESTIONS = 100
MAX_UNIT = 20


def radio() -> forms.RadioSelect:
    return forms.RadioSelect(attrs={"class": "form-check-input"})


def same_words(text: str) -> str:
    return " ".join(text.split()).casefold()


class QuestionForm(RefusesOldPage, PlainErrors, forms.ModelForm):
    noun = "question"
    unit_number = forms.IntegerField(label="Unit", min_value=1, max_value=MAX_UNIT)
    marks = forms.IntegerField(min_value=1, max_value=100)
    question_type = forms.ChoiceField(label="Type", choices=Question.Type, widget=radio())
    difficulty = forms.ChoiceField(choices=Question.Difficulty, widget=radio())

    class Meta:
        model = Question
        fields = [
            "subject", "question_text", "unit_number", "marks", "question_type", "difficulty", "course_outcome", "bloom_level",
        ]
        labels = {"question_text": "Question", "course_outcome": "Course outcome"}
        widgets = {"question_text": forms.Textarea(attrs={"rows": 5})}
        help_texts = {"question_text": "Printed as you type it. Line breaks stay."}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        subjects = Subject.objects.filter(status=Status.ACTIVE, course__status=Status.ACTIVE)
        if self.instance.pk:
            subjects |= Subject.objects.filter(pk=self.instance.subject_id)
        self.fields["subject"].queryset = subjects
        self.fields["subject"].choices = [("", "Choose a subject"), *grouped_subjects(subjects)]
        self.fields["course_outcome"].choices = [("", "Not set"), *Question.CourseOutcome.choices]
        self.fields["bloom_level"].choices = [("", "Not set"), *bloom_choices()]
        self.paper_count = self.instance.paper_items.count() if self.instance.pk else 0
        if self.paper_count:  # its papers belong to this subject
            self.fields["subject"].disabled = True

    def clean_question_text(self):
        text = "\n".join(line.rstrip() for line in self.cleaned_data["question_text"].splitlines())
        if letters := pdf.unprintable(text):
            raise ValidationError(f"The PDF can't print {' '.join(letters[:10])}. Write it another way.")
        return text

    def clean(self):
        super().clean()
        subject, text = self.cleaned_data.get("subject"), self.cleaned_data.get("question_text")
        if not subject or not text:
            return
        others = Question.objects.filter(subject=subject).exclude(pk=self.instance.pk)
        if same_words(text) in {same_words(other) for other in others.values_list("question_text", flat=True)}:
            self.add_error("question_text", f"This question is already in the question bank for {subject}.")


def bloom_choices() -> list:
    return [(level.value, f"L{level.value} {level.label}") for level in Question.BloomLevel]


def values_in_bank(name: str) -> list:
    return list(Question.objects.order_by(name).values_list(name, flat=True).distinct())


def whole_number_choice(label: str, everything: str, choices: list) -> forms.TypedChoiceField:
    return forms.TypedChoiceField(
        label=label, coerce=int, empty_value=None, required=False, choices=[("", everything), *choices]
    )


class MapFilterForm(forms.Form):
    subject = forms.ModelChoiceField(Subject.objects.all(), required=False)
    question_type = forms.ChoiceField(label="Type", choices=[("", "All types"), *Question.Type.choices], required=False)

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["subject"].choices = grouped_subjects(Subject.objects.all())
        self.fields["marks"] = whole_number_choice("Marks", "All marks", [(marks, marks) for marks in values_in_bank("marks")])


class QuestionFilterForm(MapFilterForm):
    q = forms.CharField(label="Words in the question", required=False, widget=forms.TextInput(attrs={"type": "search"}))
    difficulty = forms.ChoiceField(choices=[("", "All levels"), *Question.Difficulty.choices], required=False)
    course_outcome = forms.ChoiceField(
        label="Course outcome", choices=[("", "All outcomes"), *Question.CourseOutcome.choices], required=False
    )
    status = forms.ChoiceField(choices=[("", "Active and inactive"), *Status.choices], required=False)

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["subject"].choices = [("", "All subjects"), *self.fields["subject"].choices]
        self.fields["unit_number"] = whole_number_choice(
            "Unit", "All units", [(unit, f"Unit {unit}") for unit in values_in_bank("unit_number")]
        )
        self.fields["bloom_level"] = whole_number_choice("Bloom's level", "All Bloom's levels", bloom_choices())
        self.order_fields([
            "q", "subject", "unit_number", "question_type", "marks", "difficulty", "course_outcome", "bloom_level", "status",
        ])


class PaperFilterForm(SubjectFilterForm):
    status = forms.ChoiceField(choices=[("", "Drafts and approved"), *QuestionPaper.State.choices], required=False)

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["q"].label = "Exam or subject"


# ---------- The pattern of a paper ----------


class PaperForm(PlainErrors, forms.Form):
    exam_name = forms.CharField(label="Exam name", max_length=150, help_text="Such as First internal test. It is printed at the top.")
    exam_date = forms.DateField(label="Exam date", widget=date_input())
    duration = forms.IntegerField(label="Duration in minutes", min_value=1, max_value=600)
    total_marks = forms.IntegerField(label="Total marks", min_value=1, max_value=1000)
    units = forms.TypedMultipleChoiceField(
        coerce=int, widget=forms.CheckboxSelectMultiple(attrs={"class": "form-check-input"}),
        error_messages=dict.fromkeys(("required", "invalid_choice"), "Choose at least one unit from this list."),
    )
    easy = forms.IntegerField(label="Easy %", min_value=0, max_value=100)
    medium = forms.IntegerField(label="Medium %", min_value=0, max_value=100)
    hard = forms.IntegerField(label="Hard %", min_value=0, max_value=100)
    skip_recent_papers = forms.IntegerField(
        label="Skip questions from recent papers", min_value=0, max_value=MOST_SKIPPED,
        help_text="How many of the last approved papers of this subject to avoid. 0 skips nothing.",
        error_messages={"required": "Enter how many recent papers to skip. 0 skips nothing."},
    )

    def __init__(self, *args, units: list[int], **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["units"].choices = [(unit, f"Unit {unit}") for unit in units]

    def clean_exam_name(self):
        name = " ".join(self.cleaned_data["exam_name"].split())
        if letters := pdf.unprintable(name):
            raise ValidationError(f"The PDF can't print {' '.join(letters[:10])}. Write it another way.")
        return name

    def difficulty(self) -> dict[str, int]:
        return {level: self.cleaned_data[level.lower()] for level in LEVELS}

    def clean(self):
        super().clean()
        if all(level.lower() in self.cleaned_data for level in LEVELS):
            total = sum(self.difficulty().values())
            if total != 100:
                self.add_error("hard", f"The mix adds up to {total}%. It has to be 100%.")


class SectionForm(PlainErrors, forms.Form):
    type = forms.ChoiceField(choices=Question.Type)
    count = forms.IntegerField(
        label="Questions", min_value=1, max_value=MAX_IN_SECTION, required=False,
        error_messages={"max_value": "Use at most %(limit_value)s questions."},
    )
    marks_each = forms.IntegerField(label="Marks each", min_value=1, max_value=100, required=False)

    def clean(self):
        """An empty row is left out, but half a row is a mistake."""
        super().clean()
        count, marks = self.cleaned_data.get("count"), self.cleaned_data.get("marks_each")
        if count is None and marks is not None and "count" not in self.errors:
            self.add_error("count", "Enter the number of questions.")
        if marks is None and count is not None and "marks_each" not in self.errors:
            self.add_error("marks_each", "Enter the marks.")


class BaseSections(forms.BaseFormSet):
    default_error_messages = forms.BaseFormSet.default_error_messages | {
        "too_many_forms": f"Use at most {MAX_SECTIONS} sections.",
    }

    def sections(self) -> list[dict]:
        """In the form that the generator takes. The names come from the order: A, B, C."""
        filled = [form.cleaned_data for form in self.forms if form.cleaned_data.get("count")]
        return [
            {"name": chr(ord("A") + place), "type": row["type"], "count": row["count"], "marks_each": row["marks_each"]}
            for place, row in enumerate(filled)
        ]

    def clean(self):
        if any(self.errors):
            return
        sections = self.sections()
        if not sections:
            raise ValidationError("Add at least one section.")
        if sum(section["count"] for section in sections) > MAX_QUESTIONS:
            raise ValidationError(f"Use at most {MAX_QUESTIONS} questions in one paper.")


SectionFormSet = forms.formset_factory(
    SectionForm, formset=BaseSections, extra=1, max_num=MAX_SECTIONS, absolute_max=MAX_SECTIONS + 1, validate_max=True,
)
