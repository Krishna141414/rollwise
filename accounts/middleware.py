from django.shortcuts import redirect
from django.urls import reverse
from django.utils.cache import add_never_cache_headers


class MustChangePasswordMiddleware:
    """Keeps a user with a temporary password on the change password page."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        if request.user.is_authenticated and request.user.must_change_password:
            if request.path not in (reverse("password_change"), reverse("logout")):
                return redirect("password_change")
        return self.get_response(request)


class NothingToGoBackToMiddleware:
    """The browser may not keep a page of a logged-in user. Otherwise Back shows it to the next person at the computer."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        response = self.get_response(request)
        if request.user.is_authenticated:
            add_never_cache_headers(response)
        return response
