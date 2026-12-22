from django.conf import settings
from django.contrib.auth.decorators import login_not_required
from django.http import Http404, HttpResponseServerError
from django.shortcuts import render
from django.template.loader import render_to_string
from django.views.generic import TemplateView

from accounts.mixins import AdminRequiredMixin, StudentRequiredMixin

from .navigation import ADMIN_PAGES, build_navigation
from .styleguide import sample_for


class AdminDashboardView(AdminRequiredMixin, TemplateView):
    template_name = "core/admin_dashboard.html"


class StudentDashboardView(StudentRequiredMixin, TemplateView):
    template_name = "core/student_dashboard.html"


@login_not_required
def styleguide(request):
    """Shows sample content only, so it needs no login. It doesn't exist outside development."""
    if not settings.DEBUG:
        raise Http404
    context = {
        "nav_items": build_navigation(ADMIN_PAGES, "/manage/"),
        "samples": [sample_for("light"), sample_for("dark")],
    }
    return render(request, "core/styleguide.html", context)


def server_error(request):
    # Without the request, because looking up the user could fail for the same reason the page did.
    return HttpResponseServerError(render_to_string("500.html", {"brand_name": settings.BRAND_NAME}))
