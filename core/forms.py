from django.forms.renderers import TemplatesSetting


class FormRenderer(TemplatesSetting):
    """Makes {{ form.name.as_field_group }} use our own label, help and error layout."""

    field_template_name = "components/field.html"
