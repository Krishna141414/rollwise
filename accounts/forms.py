from django import forms
from django.contrib.auth.forms import AuthenticationForm, PasswordChangeForm
from django.core.exceptions import ValidationError

from .models import User


class LoginForm(AuthenticationForm):
    error_messages = {
        **AuthenticationForm.error_messages,
        "invalid_login": "Wrong username or password.",
    }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["username"].error_messages["required"] = "Enter your username."
        self.fields["password"].error_messages["required"] = "Enter your password."

    def clean_username(self):
        """Roll numbers are stored in capitals. An exact username always wins."""
        typed = self.cleaned_data["username"]
        return typed if User.objects.filter(username=typed).exists() else typed.upper()


def password_field(label, required_message, help_text="", **attrs):
    return forms.CharField(
        label=label,
        strip=False,
        widget=forms.PasswordInput(attrs={"autocomplete": "new-password", **attrs}),
        error_messages={"required": required_message},
        help_text=help_text,
    )


class ChangePasswordForm(PasswordChangeForm):
    error_messages = {
        "password_incorrect": "This is not your current password.",
        "password_mismatch": "The new passwords are not the same.",
    }
    old_password = password_field(
        "Current password", "Enter your current password.", autocomplete="current-password", autofocus=True
    )
    new_password1 = password_field(
        "New password",
        "Enter a new password.",
        help_text="At least 8 characters, with a letter. Don't use your name or username.",
    )
    new_password2 = password_field("Repeat new password", "Repeat the new password.")

    def clean_new_password1(self):
        new_password = self.cleaned_data["new_password1"]
        if self.user.check_password(new_password):
            raise ValidationError("The new password must be different from the current one.")
        return new_password

    def validate_password_for_user(self, user, password_field_name="new_password1"):
        # Django shows a weak password under the repeat field. It belongs to the first one.
        super().validate_password_for_user(user, "new_password1")
