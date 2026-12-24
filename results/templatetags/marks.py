from django import template

from results.services import number_text

register = template.Library()
register.filter("marks", number_text)
