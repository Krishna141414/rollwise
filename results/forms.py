from decimal import Decimal

from django import forms
from django.core.exceptions import ValidationError

from academics.forms import grouped_courses, semester_choices
from academics.models import Course
from attendance.forms import ClassFilterForm
from core.forms import ExcelUploadForm, PlainErrors

from .models import GradeRule
from .services import marks_problem, number_text

MAX_GRADES = 15


class ResultUploadForm(ExcelUploadForm):
    update_existing = forms.BooleanField(
        label="Update existing marks", required=False,
        help_text="For corrections and supplementary exams. You see the old and new marks before anything is saved.",
    )


class ResultFilterForm(ClassFilterForm):
    outcome = forms.ChoiceField(
        label="Result", required=False,
        choices=[("", "All results"), ("passed", "Passed every subject"), ("failed", "Failed a subject")],
    )


class SheetForm(forms.Form):
    course = forms.ModelChoiceField(Course.objects.all())
    semester = forms.TypedChoiceField(coerce=int)

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["course"].choices = grouped_courses(Course.objects.all())
        self.fields["semester"].choices = semester_choices()[1:]


class NumberField(forms.DecimalField):
    """A plain text input, because a number input changes when it is scrolled."""

    default_error_messages = {
        "invalid": "Enter a number, such as 25 or 25.5.",
        "max_decimal_places": "Use at most 2 decimal places.",
        "max_digits": "This number is too large.",
        "max_whole_digits": "This number is too large.",
    }

    def __init__(self, **kwargs):
        widget = forms.TextInput(attrs={"inputmode": "decimal", "autocomplete": "off"})
        super().__init__(**{"min_value": 0, "decimal_places": 2, "widget": widget} | kwargs)

    def prepare_value(self, value):
        return number_text(value) if isinstance(value, Decimal) else value


class MarksForm(PlainErrors, forms.Form):
    internal_marks = NumberField(label="Internal marks", max_digits=6)
    external_marks = NumberField(label="External marks", max_digits=6)
    reason = forms.CharField(
        max_length=200, widget=forms.TextInput(attrs={"autocomplete": "off"}),
        help_text="Such as Rechecked, or Supplementary exam. Kept in the audit log.",
    )

    def __init__(self, *args, subject, **kwargs):
        super().__init__(*args, **kwargs)
        self.subject = subject

    def clean(self):
        super().clean()
        marks = [self.cleaned_data.get(name) for name in ("internal_marks", "external_marks")]
        if None not in marks and (problem := marks_problem(self.subject, *marks)):
            raise ValidationError(problem)


class RuleForm(PlainErrors, forms.Form):
    grade = forms.CharField(max_length=5, widget=forms.TextInput(attrs={"autocomplete": "off"}))
    min_percent = NumberField(
        label="From %", max_value=100, max_digits=5, error_messages={"required": "Enter where the grade starts."},
    )
    grade_points = NumberField(label="Grade points", max_digits=4)

    use_required_attribute = False

    def clean_grade(self):
        return self.cleaned_data["grade"].upper()


class BaseRules(forms.BaseFormSet):
    default_error_messages = forms.BaseFormSet.default_error_messages | {
        "too_many_forms": f"Use at most {MAX_GRADES} grades.",
    }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for form in self.forms:
            form.empty_permitted = False  # a row that isn't needed is removed, not left empty

    def rules(self) -> list[GradeRule]:
        return sorted((GradeRule(**form.cleaned_data) for form in self.forms), key=lambda rule: -rule.min_percent)

    def clean(self):
        if any(self.errors):
            return
        rules = self.rules()
        for rule, next_rule in zip(rules, rules[1:]):
            if rule.min_percent == next_rule.min_percent:
                raise ValidationError(f"Two grades start at {number_text(rule.min_percent)}%. Give each its own percentage.")
        names = [rule.grade for rule in rules]
        if twice := next((name for name in names if names.count(name) > 1), None):
            raise ValidationError(f"{twice} is there twice. Keep only one.")
        if not rules or rules[-1].min_percent != 0:
            raise ValidationError("One grade has to start at 0%. It is the fail grade.")
        if rules[-1].grade_points != 0:
            raise ValidationError(f"{rules[-1].grade} starts at 0%, so it is the fail grade and has 0 points.")
        if len(rules) < 2:
            raise ValidationError("Add at least one grade to pass with.")


RuleFormSet = forms.formset_factory(
    RuleForm, formset=BaseRules, extra=0, max_num=MAX_GRADES, absolute_max=MAX_GRADES + 1, validate_max=True,
)
