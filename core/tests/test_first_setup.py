import io

import pytest
from cryptography.fernet import Fernet
from django.conf import settings as project_settings
from django.core.management import CommandError, call_command

from accounts.models import User
from config import make_env
from core.management.commands import first_setup

EXAMPLE = (project_settings.BASE_DIR / ".env.example").read_text(encoding="utf8")


# ---------- .env ----------


@pytest.fixture
def folder(tmp_path):
    (tmp_path / ".env.example").write_text(EXAMPLE, encoding="utf8")
    return tmp_path


def values(path):
    lines = [line for line in path.read_text(encoding="utf8").splitlines() if line and not line.startswith("#")]
    return dict(line.split("=", 1) for line in lines)


def test_a_new_env_gets_its_own_random_keys_and_the_safe_defaults(folder, tmp_path_factory):
    assert make_env.make_env(folder)
    made, example = values(folder / ".env"), values(folder / ".env.example")
    assert len(made["SECRET_KEY"]) >= 50
    Fernet(made["FACE_KEY"])  # stops with an error when it isn't a real key
    assert {name: made[name] for name in made if name not in ("SECRET_KEY", "FACE_KEY")} == {
        name: example[name] for name in example if name not in ("SECRET_KEY", "FACE_KEY")
    }
    other = tmp_path_factory.mktemp("other")
    (other / ".env.example").write_text(EXAMPLE, encoding="utf8")
    make_env.make_env(other)
    assert values(other / ".env")["SECRET_KEY"] != made["SECRET_KEY"]
    assert values(other / ".env")["FACE_KEY"] != made["FACE_KEY"]


def test_an_existing_env_is_never_touched(folder):
    (folder / ".env").write_text("SECRET_KEY=mine\n", encoding="utf8")
    assert not make_env.make_env(folder)
    assert (folder / ".env").read_text(encoding="utf8") == "SECRET_KEY=mine\n"


def test_no_new_key_while_faces_of_the_old_key_exist(folder):
    faces = folder / "private" / "faces"
    faces.mkdir(parents=True)
    (faces / "a.bin").write_bytes(b"x")
    with pytest.raises(SystemExit, match="old .env"):
        make_env.make_env(folder)
    assert not (folder / ".env").exists()


# ---------- Admin and demo data ----------


@pytest.fixture
def calls(monkeypatch):
    made = []

    def pretend(name, **options):
        made.append(name)
        if name == "createsuperuser":
            User.objects.create_superuser("office", "office@example.com", "Right-pass-1", name="Office Admin")

    monkeypatch.setattr(first_setup, "call_command", pretend)
    return made


def answer(monkeypatch, text):
    monkeypatch.setattr("builtins.input", lambda question: text)


@pytest.mark.django_db
@pytest.mark.parametrize(("text", "expected"), [
    ("y", ["createsuperuser", "seed_demo"]), (" YES ", ["createsuperuser", "seed_demo"]),
    ("", ["createsuperuser"]), ("n", ["createsuperuser"]),
])
def test_a_new_database_gets_an_admin_and_the_demo_data_only_when_wanted(calls, monkeypatch, settings, text, expected):
    settings.DEMO_MODE = True
    answer(monkeypatch, text)
    call_command("first_setup", stdout=io.StringIO())
    assert calls == expected


@pytest.mark.django_db
def test_an_existing_admin_and_existing_students_are_left_alone(calls, monkeypatch, settings, admin, student):
    settings.DEMO_MODE = True
    answer(monkeypatch, "y")
    call_command("first_setup", stdout=io.StringIO())
    assert calls == []


@pytest.mark.django_db
def test_demo_data_is_not_offered_without_demo_mode(calls, monkeypatch, settings, admin):
    settings.DEMO_MODE = False
    answer(monkeypatch, "y")
    call_command("first_setup", stdout=io.StringIO())
    assert calls == []


@pytest.mark.django_db
def test_setup_does_not_go_on_without_an_admin(monkeypatch):
    monkeypatch.setattr(first_setup, "call_command", lambda name, **options: None)  # as without a keyboard
    with pytest.raises(CommandError, match="no Admin"):
        call_command("first_setup", stdout=io.StringIO())
