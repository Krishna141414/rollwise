from django.contrib.auth.mixins import UserPassesTestMixin

from .models import User


class AdminRequiredMixin(UserPassesTestMixin):
    """Logged-out visitors go to login. The wrong role gets 403."""

    def test_func(self):
        return self.request.user.is_authenticated and self.request.user.user_type == User.Type.ADMIN


class StudentRequiredMixin(UserPassesTestMixin):
    def test_func(self):
        return self.request.user.is_authenticated and self.request.user.user_type == User.Type.STUDENT
