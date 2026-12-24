"""One way to make a report. Each app only describes its filters, columns and rows, and the screen, Excel and PDF
all read the same object, so they can't disagree."""
import datetime
from dataclasses import dataclass, replace
from typing import Any

from django import forms
from django.core.exceptions import ValidationError

from attendance.forms import ClassFilterForm
from results.services import number_text

from .forms import PlainErrors
from .money import group_digits, rupees


def day_text(day: datetime.date) -> str:
    return f"{day.day} {day:%b %Y}"


def as_text(value: Any, kind: str) -> str:
    """How a value looks on the screen and in the PDF. Excel gets the value itself."""
    if value is None:
        return "–"
    if kind == "money":
        return rupees(value)
    if kind == "percent":
        return f"{value:.1f}%"
    if kind == "whole":
        return group_digits(str(value))
    if kind == "marks":
        return number_text(value)
    if kind == "date":
        return day_text(value)
    return str(value)


@dataclass(frozen=True)
class Column:
    title: str
    kind: str = "text"  # text, status, date, or one of NUMBERS
    width: float = 1  # its share of the page in the PDF
    on_phone: bool = False  # the others wait behind a button on phones
    under: str = ""  # on the screen it stands small under the column before it, such as "semester {}"

    @property
    def is_number(self) -> bool:
        return self.kind in ("money", "percent", "whole", "marks")


@dataclass(frozen=True)
class Figure:
    """One number about all the rows together."""

    label: str
    value: Any
    kind: str = "whole"

    @property
    def text(self) -> str:
        return as_text(self.value, self.kind)


@dataclass(frozen=True)
class Cell:
    """One cell on the screen, with the columns that stand under it."""

    column: Column
    text: str
    note: str


class Report:
    """Fill in these attributes and load(). The first column names the row, and "Total" stands there in the last one."""

    do_not_call_in_templates = True  # a template would otherwise make an instance of the class it was given

    url_name: str
    title: str
    note: str  # what is counted, for the screen and the files
    empty: tuple[str, str]  # title and text while there is nothing to report on at all
    form_class: type[forms.Form]
    columns: list[Column]

    def __init__(self, chosen: dict[str, Any]):
        self.rows, self.figures, self.totals = self.load(chosen)

    def load(self, chosen: dict[str, Any]) -> tuple[list[list], list[Figure], list | None]:
        """The rows, the figures above them, and the last row if the columns can be added up."""
        raise NotImplementedError


def screen_cells(columns: list[Column], row: list) -> list[Cell]:
    cells = []
    for column, value in zip(columns, row):
        text = as_text(value, column.kind)
        if not column.under:
            cells.append(Cell(column, text, ""))
        elif value is not None:
            note = ", ".join(part for part in (cells[-1].note, column.under.format(text)) if part)
            cells[-1] = replace(cells[-1], note=note)
    return cells


def date_field(label: str) -> forms.DateField:
    return forms.DateField(
        label=label, required=False, widget=forms.DateInput(format="%Y-%m-%d", attrs={"type": "date"}),
        error_messages={"invalid": "Enter a date like 24/12/2026."},
    )


class PeriodForm(PlainErrors, forms.Form):
    date_from = date_field("From")
    date_to = date_field("To")

    def clean(self):
        super().clean()
        start, end = self.cleaned_data.get("date_from"), self.cleaned_data.get("date_to")
        if start and end and end < start:
            self.add_error("date_to", ValidationError(
                f"This is before the From date, {start.day} {start:%B %Y}. Choose a later date."
            ))


class ReportFilterForm(PlainErrors, ClassFilterForm):
    """Name, course and semester. Reports add their own fields."""


def describe_filters(form: forms.Form) -> str:
    """The chosen filters in words, for the files. They are read long after the page is closed."""
    parts = []
    for bound in form:
        value = form.cleaned_data.get(bound.name)
        if not value:
            continue
        if isinstance(value, datetime.date):
            value = day_text(value)
        elif type(bound.field) in (forms.ChoiceField, forms.TypedChoiceField):
            value = dict(bound.field.choices)[value]
        parts.append(f"{bound.label}: {value}")
    return "; ".join(parts) or "All records"
