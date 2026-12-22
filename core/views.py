from django.views.generic import TemplateView

from accounts.mixins import AdminRequiredMixin, StudentRequiredMixin


class AdminDashboardView(AdminRequiredMixin, TemplateView):
    template_name = "core/admin_dashboard.html"


class StudentDashboardView(StudentRequiredMixin, TemplateView):
    template_name = "core/student_dashboard.html"
