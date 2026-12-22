import pytest

from attendance import liveness
from attendance.liveness import Event, LivenessCheck, SeenFace, Step

ASHA, RAVI = 1, 2
FRONT, LEFT, RIGHT = 0.0, 0.3, -0.3
HERE = [200, 48, 200, 240]


@pytest.fixture(autouse=True)
def always_left(monkeypatch):
    monkeypatch.setattr(liveness.secrets, "choice", lambda options: "left")


class Clock:
    """Feeds one frame after another, 0.2 seconds apart."""

    def __init__(self):
        self.check, self.now = LivenessCheck(), 100.0

    def see(self, *faces, wait=0.2):
        """A face is (student, yaw), then the turn match and the box if they matter."""
        self.now += wait
        seen = []
        for student, yaw, *rest in faces:
            turn_match, box = [*rest, *[0.6, HERE][len(rest):]]
            seen.append(SeenFace(student, yaw, box, turn_match))
        return self.check.see(seen, self.now, turn_limit=0.25, turn_threshold=0.363)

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


def test_a_photo_that_leaves_for_another_persons_turn_never_passes(clock):
    clock.lock()
    events = [clock.see(*face) for face in ([(None, 0.05, 0.1)], [(None, 0.15, 0.1)], [(None, LEFT, 0.1)], [(ASHA, FRONT)])]
    assert Event.PASSED not in events and clock.check.step != Step.RETURN


def test_the_turned_face_has_to_match_the_locked_student(clock):
    clock.lock()
    assert [clock.see((None, LEFT, 0.36)) for _ in range(4)] == [None] * 4
    assert clock.check.step == Step.TURN
    assert clock.see((None, LEFT, 0.36)) == Event.TURN_NOT_MATCHED
    assert clock.check.step == Step.WAITING


def test_a_turned_face_gets_a_few_frames_to_match(clock):
    clock.lock()
    assert [clock.see((None, LEFT, match)) for match in (0.2, 0.3, 0.37)] == [None] * 3
    assert clock.check.step == Step.RETURN and clock.check.turn_score == 0.37
    assert clock.see((ASHA, FRONT)) == Event.PASSED
    assert clock.check.turn_score == 0.37  # still there for the result


def test_going_back_and_forth_gives_no_extra_tries(clock):
    clock.lock()
    events = [clock.see((None, yaw, 0.1)) for _ in range(5) for yaw in (0.2, LEFT)]
    assert events == [None] * 9 + [Event.TURN_NOT_MATCHED]


def test_a_refused_check_keeps_its_best_turn_match(clock):
    clock.lock()
    for match in (0.1, 0.21, 0.15, 0.1, 0.1):
        event = clock.see((None, LEFT, match))
    assert (event, clock.check.turn_score) == (Event.TURN_NOT_MATCHED, 0.21)


@pytest.mark.parametrize(("face", "score"), [((RAVI, LEFT, 0.2), 0.2), ((ASHA, RIGHT, 0.7), 0.7), ((RAVI, 0.1, 0.2), None)])
def test_only_a_fully_turned_face_has_a_turn_match(clock, face, score):
    clock.lock()
    clock.see((ASHA, 0.1, 0.9))  # a straight face says nothing about the turn
    assert clock.see(face) in (Event.OTHER_FACE, Event.WRONG_WAY)
    assert clock.check.turn_score == score
    clock.lock()
    assert clock.check.turn_score is None  # every check starts without one


def test_a_nearly_straight_face_must_stay_the_locked_student(clock):
    clock.lock()
    assert clock.see((None, 0.1)) is None  # one unclear picture is normal
    assert clock.see((ASHA, 0.1)) is None
    assert clock.see((None, 0.1)) is None
    assert clock.see((None, 0.2)) is None  # a turned picture in between proves nothing
    assert clock.see((None, 0.1)) == Event.NOT_MATCHED


@pytest.mark.parametrize("yaw", [FRONT, 0.2, LEFT])
@pytest.mark.parametrize("turned_first", [False, True])
def test_someone_else_fails_at_once_at_any_angle(clock, yaw, turned_first):
    clock.lock()
    if turned_first:
        clock.see((ASHA, LEFT))
    assert clock.see((RAVI, yaw)) == Event.OTHER_FACE


@pytest.mark.parametrize("turned_first", [False, True])
def test_a_face_that_disappears_starts_the_check_again(clock, turned_first):
    clock.lock()
    if turned_first:
        clock.see((None, LEFT))
    assert clock.see() == Event.LEFT
    assert clock.check.step == Step.WAITING


@pytest.mark.parametrize("turned_first", [False, True])
@pytest.mark.parametrize("box", [[400, 48, 200, 240], [250, 100, 90, 110]])  # another place, another size
def test_a_face_that_jumps_starts_the_check_again(clock, box, turned_first):
    clock.lock()
    if turned_first:
        clock.see((None, LEFT))
    assert clock.see((ASHA, FRONT, 0.6, box)) == Event.JUMPED
    assert clock.check.step == Step.WAITING


def test_a_face_may_move_along_slowly(clock):
    clock.lock()
    for x in range(200, 440, 40):
        assert clock.see((ASHA, 0.1, 0.6, [x, 48, 200, 240])) is None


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
            check.see([SeenFace(ASHA, 0, HERE)], frame, turn_limit=0.25, turn_threshold=0.363)
        asked.add(check.direction)
    assert asked == {"left", "right"}

    monkeypatch.setattr(liveness.secrets, "choice", lambda options: "right")
    clock.lock()
    clock.see((None, RIGHT))
    assert clock.see((ASHA, FRONT)) == Event.PASSED
