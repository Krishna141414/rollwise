from django.contrib.auth import SESSION_KEY
from django.contrib.auth.hashers import PBKDF2PasswordHasher
from django.contrib.sessions.models import Session
from django.utils import timezone
from django.utils.crypto import get_random_string

from .models import User

# No 0/O or 1/l/I, because the Admin reads this password out or writes it down.
PASSWORD_CHARACTERS = "abcdefghjkmnpqrstuvwxyzABCDEFGHJKLMNPQRSTUVWXYZ23456789"

# The full number of rounds takes 0.3 seconds, so an import of 2,000 students would take 10 minutes.
# Ten random characters can't be guessed anyway, and Django applies the full number at the first login.
TEMPORARY_PASSWORD_ROUNDS = 20_000


def give_temporary_password(user: User) -> str:
    """Returns the password, which can't be read again later. Every open session of the user ends."""
    password = get_random_string(10, PASSWORD_CHARACTERS)
    hasher = PBKDF2PasswordHasher()
    user.password = hasher.encode(password, hasher.salt(), TEMPORARY_PASSWORD_ROUNDS)
    user.must_change_password = True
    user.save(update_fields=["password", "must_change_password"])
    return password


def end_sessions(user: User) -> None:
    """Deletes them, because a session that is only refused works again once the user is active again."""
    for session in Session.objects.filter(expire_date__gt=timezone.now()):
        if session.get_decoded().get(SESSION_KEY) == str(user.pk):
            session.delete()


def email_is_taken(email: str, *, apart_from: User | None = None) -> bool:
    users = User.objects.filter(email__iexact=email)
    return users.exclude(pk=apart_from.pk).exists() if apart_from else users.exists()
