import unicodedata
from pathlib import Path

from django import forms
from django.core.exceptions import ValidationError
from django.forms.renderers import TemplatesSetting
from django.forms.utils import pretty_name

from . import pdf

MAX_UPLOAD_BYTES = 2 * 1024 * 1024


class FormRenderer(TemplatesSetting):
    """Makes {{ form.name.as_field_group }} use our own label, help and error layout."""

    field_template_name = "components/field.html"


class PlainErrors:
    """Goes before a form class. Replaces Django's error texts, unless a field has its own."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for name, field in self.fields.items():
            label = (field.label or pretty_name(name)).lower()
            texts = {
                "required": f"Enter the {label}.",
                "min_value": "Enter %(limit_value)s or more.",
                "max_value": "Enter %(limit_value)s or less.",
                "max_length": "Use at most %(limit_value)s characters.",
            }
            if isinstance(field, forms.ChoiceField):
                texts["required"] = texts["invalid_choice"] = f"Choose the {label}."
            if isinstance(field, forms.EmailField):
                texts["invalid"] = "Enter a full email address, such as name@example.com."
            for code, text in texts.items():
                if field.error_messages.get(code) in (None, default_text(field, code)):
                    field.error_messages[code] = text


def printed_text(form: forms.Form, field: str, what: str = "name") -> str:
    """The tidy text of a field that is printed on receipts and reports.

    Text that is already saved stays as it is, so the rest of an old record can still be edited.
    """
    text = " ".join(form.cleaned_data[field].split())
    if field not in form.changed_data:
        return text
    text = unicodedata.normalize("NFC", text)  # é can also arrive as e and an accent, which would print apart
    if not pdf.is_english(text):
        raise ValidationError(f"Use English letters, because this {what} is printed on receipts and reports.")
    return text


def default_text(field: forms.Field, code: str):
    for field_class in type(field).__mro__:
        texts = getattr(field_class, "default_error_messages", {})
        if code in texts:
            return texts[code]
    return None


class ExcelUploadForm(PlainErrors, forms.Form):
    file = forms.FileField(
        label="Choose an Excel file",
        widget=forms.FileInput(attrs={"accept": ".xlsx"}),
        error_messages={"required": "Choose an Excel file.", "empty": "This file is empty."},
    )

    def clean_file(self):
        file = self.cleaned_data["file"]
        if Path(file.name).suffix.lower() != ".xlsx":
            raise ValidationError("Choose an Excel file that ends in .xlsx.")
        if file.size > MAX_UPLOAD_BYTES:
            raise ValidationError("This file is larger than 2 MB. Split it into smaller files.")
        return file
