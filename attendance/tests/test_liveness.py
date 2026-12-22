import pytest

from attendance import liveness
from attendance.liveness import Event, LivenessCheck, SeenFace, Step

ASHA, RAVI = 1, 2
FRONT, LEFT, RIGHT = 0.0, 0.3, -0.3


@pytest.fixture(autouse=True)
def always_left(monkeypatch):
    monkeypatch.setattr(liveness.secrets, "choice", lambda options: "left")


class Clock:
    """Feeds one frame after another, 0.2 seconds apart."""

    def __init__(self):
        self.check, self.now = LivenessCheck(), 100.0

    def see(self, *faces, wait=0.2):
        self.now += wait
        return self.check.see([SeenFace(*face) for face in faces], self.now, turn_limit=0.25)

    def lock(self, student=ASHA):
        return [self.see((student, FRONT)) for _ in range(3)]


@pytest.fixture
def clock():
    return Clock()


def test_the_full_check_passes(clock):
    assert clock.lock() == [None, None, Event.LOCKED]
    assert (clock.check.step, clock.check.direction, clock.check.student) == (Step.TURN, "left", ASHA)
    assert clock.see((None, 0.15)) is None  # a turned face may not be recognised
    assert clock.check.progress == pytest.approx(0.6)
    assert clock.see((None, LEFT)) is None and clock.check.step == Step.RETURN
    assert clock.see((ASHA, 0.2)) is None  # on the way back
    assert clock.see((ASHA, FRONT)) == Event.PASSED
    assert clock.check.step == Step.WAITING and clock.check.failures == 0


def test_locking_needs_the_same_student_in_three_frames_in_a_row(clock):
    for faces in ([(ASHA, 0)], [(ASHA, 0)], [(RAVI, 0)], [(RAVI, 0)], [(None, 0)], [(RAVI, 0)], [(RAVI, 0)], [],
                  [(ASHA, 0)], [(ASHA, 0)], [(ASHA, 0.2)], [(ASHA, 0)], [(ASHA, 0)], [(ASHA, 0), (RAVI, 0)]):
        assert clock.see(*faces) is None
    assert clock.check.step == Step.WAITING


def test_the_wrong_way_fails(clock):
    clock.lock()
    assert clock.see((ASHA, RIGHT)) == Event.WRONG_WAY
    assert clock.check.step == Step.WAITING


def test_no_turn_in_six_seconds_fails(clock):
    clock.lock()
    for _ in range(29):
        assert clock.see((ASHA, FRONT)) is None
    assert clock.see((ASHA, FRONT), wait=0.4) == Event.TOO_SLOW


def test_not_coming_back_in_time_fails(clock):
    clock.lock()
    clock.see((None, LEFT))
    assert clock.see((None, LEFT), wait=6.1) == Event.TOO_SLOW


def test_a_different_face_coming_back_fails(clock):
    clock.lock()
    clock.see((None, LEFT))
    assert clock.see((RAVI, FRONT)) == Event.OTHER_FACE


def test_an_unknown_face_coming_back_never_passes(clock):
    clock.lock()
    clock.see((None, LEFT))
    assert [clock.see((None, FRONT)) for _ in range(28)] == [None] * 28
    assert clock.see((None, FRONT), wait=1) == Event.TOO_SLOW


@pytest.mark.parametrize("turned_first", [False, True])
def test_a_second_face_fails(clock, turned_first):
    clock.lock()
    if turned_first:
        clock.see((None, LEFT))
    assert clock.see((ASHA, FRONT), (None, FRONT)) == Event.SECOND_FACE


def test_a_face_may_blink_out_for_two_frames_but_not_leave(clock):
    clock.lock()
    assert [clock.see(), clock.see(), clock.see((ASHA, 0.1)), clock.see(), clock.see()] == [None] * 5
    assert clock.see() == Event.LEFT


def test_failures_count_for_one_student_only(clock):
    for expected in (1, 2, 3):
        clock.lock()
        clock.see((ASHA, RIGHT))
        assert clock.check.failures == expected
    clock.lock(RAVI)
    assert clock.check.failures == 0
    clock.see((RAVI, RIGHT))
    assert clock.check.failures == 1


def test_both_directions_are_asked_and_work(clock, monkeypatch):
    monkeypatch.undo()
    asked = set()
    for _ in range(60):
        check = LivenessCheck()
        for frame in range(3):
            check.see([SeenFace(ASHA, 0)], frame, turn_limit=0.25)
        asked.add(check.direction)
    assert asked == {"left", "right"}

    monkeypatch.setattr(liveness.secrets, "choice", lambda options: "right")
    clock.lock()
    clock.see((None, RIGHT))
    assert clock.see((ASHA, FRONT)) == Event.PASSED
