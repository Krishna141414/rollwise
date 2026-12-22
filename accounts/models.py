from django.contrib.auth.models import AbstractUser
from django.contrib.auth.models import UserManager as DjangoUserManager
from django.db import models


class UserManager(DjangoUserManager):
    def create_superuser(self, username, email=None, password=None, **extra_fields):
        # Roles come from user_type, not is_superuser, so createsuperuser has to set it.
        extra_fields["user_type"] = User.Type.ADMIN
        return super().create_superuser(username, email, password, **extra_fields)


class User(AbstractUser):
    """date_joined is the required created_date and is_active is the required status."""

    class Type(models.TextChoices):
        ADMIN = "Admin"
        STUDENT = "Student"

    first_name = None
    last_name = None
    name = models.CharField(max_length=150)
    email = models.EmailField(unique=True)
    mobile = models.CharField(max_length=15, blank=True)
    user_type = models.CharField(max_length=10, choices=Type, default=Type.STUDENT)
    must_change_password = models.BooleanField(default=False)

    objects = UserManager()

    REQUIRED_FIELDS = ["name", "email"]

    class Meta:
        db_table = "users"

    def __str__(self):
        return self.name

    def get_full_name(self):
        return self.name

    def get_short_name(self):
        return self.name
