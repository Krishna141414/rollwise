"""Made-up content for the style guide page. Nothing here comes from the database."""
from django import forms
from django.contrib import messages
from django.contrib.messages.storage.base import Message
from django.core.paginator import Paginator

from attendance.summaries import Tally

from .forms import ExcelUploadForm

SWATCHES = [
    "bg", "surface", "sunken", "line", "control", "text", "muted", "brand", "brand-tint", "accent",
    "good", "good-bg", "wait", "wait-bg", "bad", "bad-bg",
]
STATUSES = [
    "Present", "Paid", "Pass", "Approved", "Partial", "Draft", "Low attendance",
    "Absent", "Pending", "Overdue", "Fail", "Inactive",
]
FEE_ROWS = [
    ("CS25001", "Asha Verma", "B.Tech Computer Science", "3 A", "₹1,25,000.00", "Paid"),
    ("CS25002", "Ravi Rao", "B.Tech Computer Science", "3 A", "₹45,500.00", "Partial"),
    ("BC25014", "Meera Lakshminarayanan Subramaniam", "B.Com General", "3 B", "₹8,000.00", "Overdue"),
    ("DS25007", "Imran Shaikh", "B.Sc Data Science", "1 A", "₹62,000.00", "Pending"),
]


class SampleForm(forms.Form):
    name = forms.CharField(help_text="As printed on the college ID card.")
    email = forms.EmailField()
    course = forms.ChoiceField(choices=[("", "Choose a course"), ("1", "B.Tech Computer Science"), ("2", "B.Com General")])
    mobile = forms.CharField(required=False)
    password = forms.CharField(widget=forms.PasswordInput, error_messages={"required": "Enter your password."})
    notes = forms.CharField(widget=forms.Textarea(attrs={"rows": 3}), required=False)
    consent = forms.BooleanField(
        label="The student has agreed to face attendance",
        error_messages={"required": "Record the consent before you continue."},
    )


class FilterForm(forms.Form):
    q = forms.CharField(label="Name or roll number", required=True, widget=forms.TextInput(attrs={"type": "search"}))
    course = forms.ChoiceField(choices=[("", "All courses"), ("1", "B.Tech Computer Science")])
    status = forms.ChoiceField(choices=[("", "Any status"), ("1", "Paid"), ("2", "Pending")])


def sample_for(theme: str) -> dict:
    """The page shows every part twice, so ids need the theme in front to stay unique."""
    return {
        "theme": theme,
        "swatches": SWATCHES,
        "statuses": STATUSES,
        "rows": FEE_ROWS,
        "page_obj": Paginator(range(60), 25).page(2),
        "form": SampleForm(
            {f"{theme}-name": "Asha Verma", f"{theme}-email": "asha@", f"{theme}-course": "1"}, prefix=theme
        ),
        "upload": ExcelUploadForm(prefix=theme),
        "filters": FilterForm(prefix=f"{theme}-filter"),
        "tallies": [Tally(29, 32), Tally(20, 32), Tally(0, 0)],
        "steps": ["Subject", "Exam details", "Sections", "Units and difficulty", "Generate"],
        "messages": [
            Message(messages.SUCCESS, "Student added."),
            Message(messages.ERROR, "This payment is ₹2,000 more than the pending ₹8,000. Enter ₹8,000 or less."),
        ],
    }
