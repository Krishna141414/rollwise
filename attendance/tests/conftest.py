from pathlib import Path

import pytest
from cryptography.fernet import Fernet
from django.conf import settings as project_settings
from django.core.cache import cache

from attendance import face_engine
from attendance.services import give_consent, register_face, start_session
from students.services import create_student

from . import made_up
from .made_up import person

MODELS = Path(project_settings.BASE_DIR) / "private" / "models"


@pytest.fixture(autouse=True)
def private_folder(settings, tmp_path):
    """No test may touch the real faces or the real key."""
    settings.PRIVATE_DIR = tmp_path
    settings.FACE_KEY = Fernet.generate_key().decode()
    cache.clear()
    yield tmp_path
    cache.clear()


@pytest.fixture
def real_engine(settings):
    """The real models, for tests with a drawn face. They are not in git, so a new clone skips these tests."""
    from attendance.face_engine import get_engine

    if not any(MODELS.glob("*.onnx")):
        pytest.skip("Run python manage.py download_models first.")
    settings.PRIVATE_DIR = MODELS.parent
    get_engine.cache_clear()
    engine = get_engine()
    settings.PRIVATE_DIR = settings.BASE_DIR / "never-used"
    yield engine
    get_engine.cache_clear()


@pytest.fixture
def add_student(course):
    """Another student of the same class, unless the test says otherwise."""

    def add(roll_number, name="Ravi Rao", **changes):
        details = {
            "roll_number": roll_number, "name": name, "email": f"{roll_number}@example.com".lower(), "course": course,
            "semester": 3, "section": "A", "academic_year": "2026-27", "admission_year": 2025,
        }
        return create_student(**details | changes)[0]

    return add


@pytest.fixture
def enrol(admin):
    def enrol(student, number, by=admin):
        give_consent(student, by=by)
        return register_face(student, [person(number, noise=step / 20) for step in range(5)], by=by)

    return enrol


@pytest.fixture
def session(subject, student, admin):
    return start_session(subject, "A", require_liveness=True, by=admin)[0]


@pytest.fixture
def engine(monkeypatch):
    """Finds whatever the test puts in `found`, so the rules can be tested without the models."""

    class PretendEngine:
        found = []

        def faces(self, picture):
            return self.found

    pretend = PretendEngine()
    monkeypatch.setattr(face_engine, "get_engine", lambda: pretend)
    return pretend


@pytest.fixture
def face():
    def face(person, yaw=0.0, *, width=200, x=200, score=0.95, noise=0.0):
        box = [x, 48, width, int(width * 1.2)]
        return {"box": box, "score": score, "yaw": yaw, "embedding": made_up.person(person, noise)}

    return face
