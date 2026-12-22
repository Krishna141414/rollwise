from django.contrib.auth.forms import PasswordChangeForm
from django.core.exceptions import ValidationError


class ChangePasswordForm(PasswordChangeForm):
    def clean_new_password1(self):
        new_password = self.cleaned_data["new_password1"]
        if self.user.check_password(new_password):
            raise ValidationError("The new password must be different from the current one.")
        return new_password
