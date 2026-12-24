"""Shared interface parts. Each tag only fills in a template from templates/components/."""
from django import template
from django.conf import settings
from django.forms import BoundField
from django.template.loader import render_to_string
from django.urls import reverse

from core import money

register = template.Library()

STATUS_TONES = {
    "Present": "good", "Paid": "good", "Pass": "good", "Approved": "good", "Active": "good",
    "Registered": "good",
    "Partial": "wait", "Open": "wait", "Draft": "wait", "Low attendance": "wait",
    "Absent": "bad", "Pending": "bad", "Overdue": "bad", "Fail": "bad",
}
MESSAGE_TONES = {"success": "good", "warning": "wait", "error": "bad"}
TONE_ICONS = {"good": "check-circle", "wait": "exclamation-circle", "bad": "exclamation-circle"}


# The page that adds the first choice of a list in a form.
ADD_FIRST = {
    "department": ("Add a department", "department_add"),
    "course": ("Add a course", "course_add"),
    "subject": ("Add a subject", "subject_add"),
    "structure": ("Add a fee structure", "fee_structure_add"),
    "section": ("Add a student", "student_add"),
}

NO_LINK = object()


@register.inclusion_tag("components/button.html")
def button(text, variant="primary", icon="", href=NO_LINK, type="submit", modal=""):
    """With href it is a link. An empty one is an error, because the link would turn into a button that sends the form.

    A variable set with {% url ... as name %} only exists inside its own {% block %}.
    """
    if href is NO_LINK:
        href = ""
    elif not href:
        raise ValueError(f'The button "{text}" got an empty href. Is its address set in the same block?')
    return {"text": text, "variant": variant, "icon": icon, "href": href, "type": type, "modal": modal}


@register.inclusion_tag("components/pill.html")
def pill(status):
    return {"status": status, "tone": STATUS_TONES.get(str(status), "")}


@register.inclusion_tag("components/notice.html")
def notice(text, tone=""):
    return {"text": text, "tone": tone, "icon": TONE_ICONS.get(tone, "info-circle"), "urgent": tone == "bad"}


@register.inclusion_tag("components/toast.html")
def toast(message):
    tone = MESSAGE_TONES.get(message.level_tag, "")
    return {"text": message, "tone": tone, "icon": TONE_ICONS.get(tone, "info-circle"), "stays": tone in ("wait", "bad")}


@register.inclusion_tag("components/empty_state.html")
def empty_state(title, text, icon="inbox", action_text="", action_url=""):
    return {"title": title, "text": text, "icon": icon, "action_text": action_text, "action_url": action_url}


@register.inclusion_tag("components/stat.html")
def stat(label, value):
    return {"label": label, "value": value}


@register.inclusion_tag("components/meter.html")
def meter(tally):
    """A bar with a line at the attendance limit. The number has to stand beside it as text."""
    return {"tally": tally, "limit": settings.LOW_ATTENDANCE_PERCENT}


@register.inclusion_tag("components/share.html")
def share(tally):
    """The attendance of one table row: number, bar, and the word when it is low."""
    return {"tally": tally}


@register.inclusion_tag("components/fee_bar.html")
def fee_bar(account):
    """The net fee as one bar, split where one instalment ends. The amounts have to stand beside it as text."""
    segments, start = [], 0
    for part in account.parts if account.net else []:
        width, covered = (100 * amount / account.net for amount in (part.amount, part.covered))
        segments.append({
            "start": f"{start:.3f}", "width": f"{width:.3f}", "covered": f"{covered:.3f}", "is_overdue": part.is_overdue,
        })
        start += width
    return {"segments": segments}


@register.inclusion_tag("components/stepper.html")
def stepper(steps, current):
    return {"steps": steps, "current": current}


@register.inclusion_tag("components/upload_box.html")
def upload_box(field, hint):
    return {"field": field, "hint": hint}


@register.simple_block_tag
def card(content, title, span=12, link_text="", link_url=""):
    context = {"content": content, "title": title, "span": span, "link_text": link_text, "link_url": link_url}
    return render_to_string("components/card.html", context)


@register.simple_block_tag
def data_table(content, caption):
    """Give a column the class col-more to move it behind a button on phones."""
    return render_to_string("components/table.html", {"content": content, "caption": caption})


@register.inclusion_tag("components/filter_bar.html")
def filter_bar(form):
    """On phones only the first field stays in view, the search if there is one. The others wait behind a button."""
    fields = form.visible_fields()
    first = next((field for field in fields if field.name == "q"), fields[0])
    others = [field for field in fields if field is not first]
    chosen = getattr(form, "cleaned_data", {})
    return {
        "search": first, "hidden": form.hidden_fields(), "others": others,
        "in_use": sum(bool(chosen.get(field.name)) for field in others), "has_errors": any(field.errors for field in others),
    }


@register.simple_block_tag
def modal(content, id, title):
    return render_to_string("components/modal.html", {"content": content, "id": id, "title": title})


@register.filter
def rupees(amount):
    return money.rupees(amount)


@register.filter
def plain_rupees(amount):
    return money.plain_rupees(amount)


@register.filter
def whole(number):
    """1,25,000 students, with Indian grouping."""
    return money.group_digits(str(number))


@register.filter
def page_numbers(page_obj):
    """The pages around the open one, with the first and the last."""
    return page_obj.paginator.get_elided_page_range(page_obj.number, on_each_side=1, on_ends=1)


@register.filter
def add_first(field: BoundField) -> dict | None:
    """Where to go when a list that has to be filled in has nothing to choose from."""
    if field.name not in ADD_FIRST or not field.field.required or len(getattr(field.field, "choices", "  ")) > 1:
        return None
    action, url_name = ADD_FIRST[field.name]
    return {"action": action, "url": reverse(url_name)}


@register.filter
def control(field: BoundField) -> str:
    """Renders the input with the Bootstrap class that fits it."""
    kind = getattr(field.field.widget, "input_type", None)
    css_class = {"checkbox": "form-check-input", "radio": "form-check-input", "select": "form-select"}.get(
        kind, "form-control"
    )
    own_class = field.field.widget.attrs.get("class", "")
    return field.as_widget(attrs={"class": f"{css_class} {own_class}".strip()})
