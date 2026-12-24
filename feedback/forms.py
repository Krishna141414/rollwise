from django import forms

from core.forms import PlainErrors

from .services import STARS

STAR_CHOICES = [(stars, f"{stars} star{'' if stars == 1 else 's'}") for stars in STARS]


class FeedbackForm(PlainErrors, forms.Form):
    rating = forms.TypedChoiceField(
        label="Your rating", choices=STAR_CHOICES[::-1], coerce=int, widget=forms.RadioSelect,
        error_messages=dict.fromkeys(("required", "invalid_choice"), "Choose 1 to 5 stars."),
    )
    feedback_text = forms.CharField(
        label="Comment", required=False, max_length=1000, widget=forms.Textarea(attrs={"rows": 4}),
        help_text="What works well, and what should change? Up to 1,000 characters.",
    )


class FeedbackFilterForm(forms.Form):
    q = forms.CharField(
        label="Words, name or roll number", required=False, widget=forms.TextInput(attrs={"type": "search"})
    )
    rating = forms.TypedChoiceField(coerce=int, empty_value=None, required=False, choices=[("", "All ratings"), *STAR_CHOICES])
    comment = forms.ChoiceField(choices=[("", "With or without"), ("yes", "With a comment")], required=False)
