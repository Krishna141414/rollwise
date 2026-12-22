"""Django's password checks with shorter messages."""

from django.contrib.auth import password_validation


class MinimumLengthValidator(password_validation.MinimumLengthValidator):
    def get_error_message(self):
        return f"Use at least {self.min_length} characters."


class SimilarityValidator(password_validation.UserAttributeSimilarityValidator):
    def __init__(self):
        # Django checks first_name and last_name, which our User doesn't have.
        super().__init__(user_attributes=("username", "name", "email"))

    def get_error_message(self):
        return "This is too close to your %(verbose_name)s. Choose something else."


class CommonPasswordValidator(password_validation.CommonPasswordValidator):
    def get_error_message(self):
        return "This password is too easy to guess. Choose another one."


class NumericPasswordValidator(password_validation.NumericPasswordValidator):
    def get_error_message(self):
        return "This is only numbers. Add a letter."
