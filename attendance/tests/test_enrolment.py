import numpy as np
import pytest

from attendance.enrolment import SAMPLES_NEEDED, save_anyway, take_sample
from attendance.models import StudentFace
from attendance.services import AttendanceError, give_consent
from core.models import AuditLog

from .made_up import draw_face, person

pytestmark = pytest.mark.django_db

SHARP = draw_face()
TURNS = [0, 0.25, -0.25, 0, 0]


@pytest.fixture
def camera(engine, admin):
    """Sends one picture with these faces. Each is a second after the last one."""
    clock = iter(range(100, 1000))

    def send(student, *faces, picture=SHARP, start=False, now=None):
        engine.found = list(faces)
        return take_sample(student, picture, by=admin, start=start, now=now or next(clock))

    return send


@pytest.fixture
def willing(student, admin):
    give_consent(student, by=admin)
    return student


def test_five_good_samples_register_the_face(camera, willing, face):
    answers = [camera(willing, face(1, turn, noise=0.1 * step)) for step, turn in enumerate(TURNS)]
    assert [answer["taken"] for answer in answers] == [1, 2, 3, 4, 5]
    assert [answer["done"] for answer in answers] == [False] * 4 + [True]
    assert "to your left" in answers[0]["message"] and answers[0]["turn"]["direction"] == "left"
    assert "to your right" in answers[1]["message"]
    assert StudentFace.objects.get().student == willing


def test_no_consent_means_no_sample(camera, student, face):
    with pytest.raises(AttendanceError, match="consent"):
        camera(student, face(1))


@pytest.mark.parametrize(
    ("faces", "picture", "message"),
    [
        ([], SHARP, "No face"),
        ([], draw_face(light=0.05), "too dark"),
        ([{}, {}], SHARP, "More than one face"),
        ([{"width": 119}], SHARP, "Come closer"),
        ([{"score": 0.89}], SHARP, "isn't clear"),
        ([{}], draw_face(light=0.15), "too dark"),
        ([{}], np.full((480, 640, 3), 128, np.uint8), "blurry"),
        ([{"yaw": 0.3}], SHARP, "straight at the camera"),
    ],
)
def test_a_bad_sample_is_refused_and_says_why(camera, willing, face, faces, picture, message):
    answer = camera(willing, *[face(1, **details) for details in faces], picture=picture)
    assert message in answer["message"] and answer["problem"] and answer["taken"] == 0


def test_the_slight_turn_has_a_direction_and_a_limit(camera, willing, face):
    camera(willing, face(1))
    for yaw, taken in ((0, 1), (-0.25, 1), (0.6, 1), (0.25, 2)):
        assert camera(willing, face(1, yaw))["taken"] == taken


def test_two_samples_are_never_the_same_moment(camera, willing, face):
    camera(willing, face(1), now=50)
    assert camera(willing, face(1, 0.25), now=50.2)["taken"] == 1
    assert camera(willing, face(1, 0.25), now=51)["taken"] == 2


def test_a_different_person_halfway_is_refused(camera, willing, face):
    camera(willing, face(1))
    answer = camera(willing, face(2, 0.25))
    assert answer["taken"] == 1 and "different person" in answer["message"]


def test_starting_again_forgets_the_samples(camera, willing, face):
    camera(willing, face(1))
    assert camera(willing, face(2), start=True)["taken"] == 1
    assert camera(willing, face(2, 0.25))["taken"] == 2


def test_a_face_of_another_student_is_saved_only_after_a_warning(camera, willing, face, add_student, enrol, admin):
    other = add_student("CS2", name="Ravi Rao")
    enrol(other, 1)
    answers = [camera(willing, face(1, turn)) for turn in TURNS]
    assert not answers[-1]["done"] and answers[-1]["looks_like"] == {"name": "Ravi Rao", "roll": "CS2"}
    assert not StudentFace.objects.filter(student=willing).exists()

    save_anyway(willing, by=admin)
    assert StudentFace.objects.filter(student=willing, status="Active").count() == 1
    assert AuditLog.objects.filter(action="Face enrolled").first().new_value == {"samples": 5, "looks_like": "CS2"}


def test_save_anyway_needs_all_samples(camera, willing, face, admin):
    with pytest.raises(AttendanceError, match="Start again"):
        save_anyway(willing, by=admin)
    camera(willing, face(1))
    with pytest.raises(AttendanceError, match="Start again"):
        save_anyway(willing, by=admin)
    assert SAMPLES_NEEDED == 5


def test_a_drawn_face_registers_with_the_real_models(real_engine, willing, admin):
    for number, turn in enumerate([0, 0.35, -0.35, 0, 0.02]):
        answer = take_sample(willing, draw_face(turn), by=admin, now=100 + number)
        assert answer["taken"] == number + 1, answer["message"]
    assert answer["done"] and StudentFace.objects.get().status == "Active"


def test_the_next_step_is_not_shown_as_a_warning(student, admin, engine, face):
    give_consent(student, by=admin)
    picture = draw_face()
    engine.found = [face(1)]
    take_sample(student, picture, by=admin, start=True, now=0)
    assert take_sample(student, picture, by=admin, now=0.1)["tone"] == ""  # still has to turn
    engine.found = []
    assert take_sample(student, picture, by=admin, now=0.2)["tone"] == "wait"
