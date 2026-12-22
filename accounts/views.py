from django.contrib import messages
from django.contrib.auth.views import PasswordChangeView
from django.shortcuts import redirect
from django.urls import reverse_lazy

from .forms import ChangePasswordForm
from .models import User


def home(request):
    if request.user.user_type == User.Type.ADMIN:
        return redirect("admin_dashboard")
    return redirect("student_dashboard")


class ChangePasswordView(PasswordChangeView):
    form_class = ChangePasswordForm
    template_name = "accounts/password_change.html"
    success_url = reverse_lazy("home")

    def form_valid(self, form):
        form.user.must_change_password = False  # saved together with the new password
        messages.success(self.request, "Password changed.")
        return super().form_valid(form)
