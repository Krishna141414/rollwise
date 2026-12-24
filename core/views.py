from django.conf import settings
from django.contrib.auth.decorators import login_not_required
from django.http import Http404, HttpResponseServerError
from django.shortcuts import render
from django.template.loader import render_to_string
from django.views.generic import ListView, TemplateView

from accounts.mixins import AdminRequiredMixin, StudentRequiredMixin
from papers.models import Question

from .audit_log import AuditFilterForm, explain, find_rows
from .dashboard import office_numbers, student_numbers
from .how_it_works import SECTIONS, accuracy_numbers, example_paper, face_drawing, face_steps, paper_steps
from .navigation import ADMIN_PAGES, build_navigation
from .models import AuditLog
from .styleguide import sample_for


class AdminDashboardView(AdminRequiredMixin, TemplateView):
    template_name = "core/admin_dashboard.html"

    def get_context_data(self, **kwargs):
        return super().get_context_data(limit=settings.LOW_ATTENDANCE_PERCENT, **office_numbers(), **kwargs)


class StudentDashboardView(StudentRequiredMixin, TemplateView):
    template_name = "core/student_dashboard.html"

    def get_context_data(self, **kwargs):
        student = self.request.user.student
        return super().get_context_data(
            student=student, limit=settings.LOW_ATTENDANCE_PERCENT, **student_numbers(student), **kwargs
        )


class AuditLogView(AdminRequiredMixin, ListView):
    """Only for reading. A ListView answers GET and nothing else."""

    template_name = "core/audit_log.html"
    paginate_by = 25

    def get_queryset(self):
        self.filters = AuditFilterForm(self.request.GET)
        self.is_valid = self.filters.is_valid()
        return find_rows(self.filters.cleaned_data) if self.is_valid else AuditLog.objects.none()

    def get_context_data(self, **kwargs):
        context = super().get_context_data(
            tab="audit_log", filters=self.filters, is_valid=self.is_valid,
            is_filtered=any(self.filters.cleaned_data.values()), **kwargs,
        )
        context["page_obj"].object_list = explain(context["page_obj"].object_list)
        return context


class FaceStepsView(AdminRequiredMixin, TemplateView):
    template_name = "core/how_it_works_face.html"

    def get_context_data(self, **kwargs):
        return super().get_context_data(steps=face_steps(), **face_drawing(), **kwargs)


class PaperStepsView(AdminRequiredMixin, TemplateView):
    template_name = "core/how_it_works_paper.html"

    def get_context_data(self, **kwargs):
        example = example_paper()
        if not example:
            return super().get_context_data(bank_is_empty=not Question.objects.exists(), sections=SECTIONS, **kwargs)
        return super().get_context_data(example=example, steps=paper_steps(example), **kwargs)


class FaceAccuracyView(AdminRequiredMixin, TemplateView):
    template_name = "core/how_it_works_accuracy.html"

    def get_context_data(self, **kwargs):
        return super().get_context_data(**accuracy_numbers(), **kwargs)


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
