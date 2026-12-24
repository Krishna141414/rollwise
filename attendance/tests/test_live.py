"""What the live attendance screen is told after each picture."""
import pytest

from attendance import live, liveness
from attendance.live import process_picture, strangers_seen
from attendance.models import Attendance
from attendance.services import (
    close_session, give_consent, mark_by_hand, register_face, start_session, withdraw_consent,
)

from .made_up import draw_face, person

pytestmark = pytest.mark.django_db

PICTURE = draw_face()


@pytest.fixture(autouse=True)
def always_left(monkeypatch):
    monkeypatch.setattr(liveness.secrets, "choice", lambda options: "left")


@pytest.fixture
def show(engine):
    """Sends one picture with these faces, 0.2 seconds after the last one."""
    clock = {"now": 100.0}

    def show(session, *faces, wait=0.2, picture=PICTURE):
        clock["now"] += wait
        engine.found = list(faces)
        return process_picture(session, picture, now=clock["now"])

    return show


@pytest.fixture
def group(subject, student, admin):
    return start_session(subject, "A", require_liveness=False, by=admin)[0]


def test_one_by_one_marks_present_only_after_the_head_turn(session, student, enrol, show, face):
    enrol(student, 1)
    assert show(session)["message"] == "Look at the camera"
    answers = [show(session, face(1)) for _ in range(3)]
    assert answers[0]["faces"][0]["name"] == ""  # the name appears once the face is locked
    assert answers[2]["message"] == "Turn your head to your left"
    assert answers[2]["turn"] == {"direction": "left", "progress": 0}
    assert answers[2]["faces"][0]["name"] == "Asha Verma" and answers[2]["faces"][0]["locked"]
    assert not Attendance.objects.exists()

    assert show(session, face(1, 0.3))["message"] == "Now look back at the camera"
    answer = show(session, face(1))

    row = Attendance.objects.get()
    assert (row.student, row.attendance_status, row.recognition_method, row.liveness_passed) == (
        student, "Present", "Face", "Yes"
    )
    assert row.confidence_score > 0.9
    assert answer["message"] == "Marked present: Asha Verma" and answer["tone"] == "good"
    assert [mark["name"] for mark in answer["marked"]] == ["Asha Verma"]
    assert answer["counts"] == {"present": 1, "class": 1}


@pytest.mark.parametrize("helper_is_registered", [False, True])
@pytest.mark.parametrize("helper_turns", [[0, 0.1, 0.2, 0.3, 0.3], [0.2, 0.3, 0.3], [0.3] * 8, [0.05, 0.3]])
def test_another_person_can_not_turn_for_a_photo(
    session, student, add_student, enrol, show, face, helper_is_registered, helper_turns
):
    enrol(student, 1)
    if helper_is_registered:
        enrol(add_student("0099"), 9)
    for _ in range(3):
        locked = show(session, face(1))
    assert locked["turn"]
    for yaw in helper_turns:
        show(session, face(9, yaw))
    for _ in range(2):
        show(session, face(1))
    assert not Attendance.objects.exists()


@pytest.fixture
def pass_check(show, face):
    def pass_check(session, person=1, **turned):
        for _ in range(3):
            show(session, face(person))
        show(session, face(person, 0.3, **turned))
        return show(session, face(person))

    return pass_check


def test_the_turn_is_compared_with_the_turned_samples_not_the_straight_ones(session, student, admin, show, face):
    give_consent(student, by=admin)
    front, left, right = person(1), person(11), person(12)
    register_face(student, [front, left, right, front, front], by=admin)
    for turned, step in ((1, "Turn your head to your left"), (11, "Now look back at the camera")):
        for _ in range(3):
            show(session, face(1))
        assert show(session, face(turned, 0.3))["message"] == step
        show(session, wait=10)


def test_a_turn_may_score_below_the_normal_limit(session, student, enrol, pass_check, face, settings):
    settings.FACE_MATCH_THRESHOLD, settings.FACE_TURN_THRESHOLD = 0.5, 0.45
    enrol(student, 1)
    assert 0.45 < float(face(1, noise=1.7)["embedding"] @ person(1, noise=1 / 20)) < 0.5
    assert pass_check(session, noise=1.7)["message"] == "Marked present: Asha Verma"
    assert Attendance.objects.get().confidence_score > 0.9  # the straight face, not the turned one


@pytest.mark.parametrize(
    ("then", "message"),
    [
        ([{"person": 9, "yaw": 0.3}] * 5, "The turned face didn't match"),
        ([{"person": 9}] * 2, "The face stopped matching"),
        ([{"person": 1, "x": 420}], "The face jumped to another place"),
        ([None], "The face left the picture"),
    ],
)
def test_each_failed_check_says_why(session, student, enrol, show, face, then, message):
    enrol(student, 1)
    for _ in range(3):
        show(session, face(1))
    for details in then:
        answer = show(session, *([face(**details)] if details else []))
    assert message in answer["message"] and answer["tone"] == "wait"


def test_withdrawing_consent_during_the_check_never_marks(session, student, enrol, show, face, admin):
    enrol(student, 1)
    for _ in range(3):
        show(session, face(1))
    withdraw_consent(student, by=admin)
    for yaw in (0.3, 0.3, 0.3, 0.3, 0.3, 0):
        show(session, face(1, yaw))
    assert not Attendance.objects.exists()


def test_demo_mode_shows_the_turn_match(session, student, enrol, pass_check, settings):
    settings.DEMO_MODE = True
    enrol(student, 1)
    (mark,) = pass_check(session, noise=1)["marked"]
    assert mark["score"] > 0.9 and 0.5 < mark["turn_score"] < 0.9
    row = Attendance.objects.get()
    assert live.describe_mark(row)["turn_score"] == mark["turn_score"]  # also after the page reloads
    settings.DEMO_MODE = False
    assert live.describe_mark(row)["turn_score"] is None


@pytest.fixture
def refuse(show, face):
    """A photo of person 1 locks, then person 9 turns for it."""

    def refuse(session, *turns):
        for _ in range(3):
            show(session, face(1))
        for yaw in turns:
            answer = show(session, face(9, yaw))
        show(session, wait=3)
        return answer

    return refuse


def test_demo_mode_lists_refused_checks(session, student, enrol, refuse, face, settings):
    settings.DEMO_MODE = True
    enrol(student, 1)
    best = max(0, *(float(person(1, noise=step / 20) @ person(9)) for step in (1, 2)))
    (entry,) = refuse(session, *[0.3] * 5)["refused"]
    assert entry["name"] == "Asha Verma" and entry["time"]
    assert entry["text"] == f"Refused: the turned face didn't match, turn match {best:.2f}"
    (second,) = refuse(session, 0, 0)["refused"]
    assert second["text"] == "Refused: the face stopped matching, no turn match"
    assert live.refused_checks(session) == [second, entry]  # newest first, also after the page reloads

    settings.DEMO_MODE = False
    assert live.refused_checks(session) == []
    settings.DEMO_MODE = True
    close_session(session)
    assert live.refused_checks(session) == []


def test_without_demo_mode_refused_checks_are_not_kept(session, student, enrol, refuse, settings):
    settings.DEMO_MODE = False
    enrol(student, 1)
    assert refuse(session, *[0.3] * 5)["refused"] == []
    settings.DEMO_MODE = True
    assert live.refused_checks(session) == []


def test_a_passed_check_is_not_listed_as_refused(session, student, enrol, pass_check, settings):
    settings.DEMO_MODE = True
    enrol(student, 1)
    assert pass_check(session)["refused"] == [] and live.refused_checks(session) == []


def test_without_demo_mode_the_turn_match_is_not_kept(session, student, enrol, pass_check, settings):
    settings.DEMO_MODE = False
    enrol(student, 1)
    (mark,) = pass_check(session)["marked"]
    settings.DEMO_MODE = True
    assert mark["turn_score"] is None and live.describe_mark(Attendance.objects.get())["turn_score"] is None


def test_a_flat_photo_is_never_marked(session, student, enrol, show, face):
    enrol(student, 1)
    for _ in range(200):
        show(session, face(1))
    assert not Attendance.objects.exists()


def test_after_three_failed_checks_it_suggests_marking_by_hand(session, student, enrol, show, face):
    enrol(student, 1)
    seen = []
    for _ in range(3):
        for _ in range(3):
            show(session, face(1))
        seen.append(show(session, face(1, -0.3)))
        show(session, wait=3)
    assert [answer["by_hand"] for answer in seen] == [False, False, True]
    assert "other way" in seen[0]["message"] and "by hand" in seen[2]["message"]


def test_the_result_stays_on_screen_long_enough_to_read(session, student, enrol, show, face):
    enrol(student, 1)
    for _ in range(3):
        show(session, face(1))
    show(session, face(1, -0.3))
    assert "other way" in show(session, face(1))["message"]
    assert "other way" not in show(session, face(1), wait=3)["message"]


def test_the_next_person_never_carries_the_last_name(session, student, enrol, show, face):
    enrol(student, 1)
    for shown in ([face(1)], [face(1)], [face(1)], [face(1, 0.3)], [face(1)]):
        answer = show(session, *shown)
    assert answer["faces"][0]["name"] == "Asha Verma"
    answer = show(session, face(9))
    assert answer["message"] == "Marked present: Asha Verma" and answer["faces"][0]["name"] == ""


def test_the_same_person_again_is_already_marked(session, student, enrol, show, face, admin):
    enrol(student, 1)
    mark_by_hand(session, student, "Present", "Testing", by=admin)
    answers = [show(session, face(1)) for _ in range(3)]
    assert answers[2]["message"] == "Asha Verma is already marked present"
    assert answers[2]["turn"] is None and Attendance.objects.count() == 1


@pytest.mark.parametrize(
    ("faces", "picture", "message"),
    [
        ([{}, {}], PICTURE, "One person at a time"),
        ([{"width": 60}], PICTURE, "Come closer"),
        ([], draw_face(light=0.05), "too dark"),
        ([{"person": 1, "yaw": 0.2}], PICTURE, "Look straight at the camera"),
    ],
)
def test_each_problem_has_its_own_message(session, student, enrol, show, face, faces, picture, message):
    enrol(student, 1)
    answer = show(session, *[face(**{"person": 9} | details) for details in faces], picture=picture)
    assert message in answer["message"]


def test_people_far_behind_do_not_block_one_by_one(session, student, enrol, show, face):
    enrol(student, 1)
    answers = [show(session, face(1), face(9, width=50)) for _ in range(3)]
    assert answers[2]["message"] == "Turn your head to your left"


def test_a_stranger_is_listed_once_per_visit(session, student, enrol, show, face):
    enrol(student, 1)
    answers = [show(session, face(9)) for _ in range(12)]
    assert "not recognised" in answers[-1]["message"] and answers[-1]["by_hand"]
    assert len(strangers_seen(session)) == 1 == sum(len(answer["strangers"]) for answer in answers)
    assert strangers_seen(session)[0]["score"] < 0.5
    for _ in range(4):
        show(session)
    for _ in range(12):
        show(session, face(9))
    assert len(strangers_seen(session)) == 2
    assert not Attendance.objects.exists()


def test_a_stranger_in_the_dark_or_looking_away_is_not_listed(session, student, enrol, show, face):
    enrol(student, 1)
    for _ in range(12):
        assert "too dark" in show(session, face(9), picture=draw_face(light=0.15))["message"]
        show(session, face(1, 0.3), wait=0.2)
    assert strangers_seen(session) == []


def test_a_class_with_no_registered_faces_says_so(session, student, show, face):
    assert "Nobody in this class has a registered face" in show(session, face(9))["message"]


def test_group_marks_several_at_once_without_liveness(group, student, add_student, enrol, show, face):
    other = add_student("CS2")
    enrol(student, 1)
    enrol(other, 2)
    faces = [face(1, x=0), face(2, x=200), face(9, x=400)]
    for _ in range(2):
        assert show(group, *faces)["marked"] == []
    answer = show(group, *faces)
    assert {mark["name"] for mark in answer["marked"]} == {"Asha Verma", "Ravi Rao"}
    assert set(Attendance.objects.values_list("liveness_passed", flat=True)) == {"Not checked"}
    assert answer["counts"] == {"present": 2, "class": 2}
    assert show(group, *faces)["marked"] == []
    for _ in range(6):
        answer = show(group, *faces)
    assert len(strangers_seen(group)) == 1
    assert [seen["locked"] for seen in answer["faces"]] == [True, True, False]


def test_group_needs_three_frames_in_a_row(group, student, enrol, show, face):
    enrol(student, 1)
    for shown in ([face(1)], [face(1)], [], [face(1)], [face(1)]):
        show(group, *shown)
    assert not Attendance.objects.exists()
    show(group, face(1))
    assert Attendance.objects.count() == 1


def test_boxes_are_parts_of_the_picture(session, student, enrol, show, face):
    enrol(student, 1)
    seen = show(session, face(1, x=64, width=160))["faces"][0]
    assert seen["box"] == [0.1, 0.1, 0.25, 0.4]


def test_a_pause_starts_the_check_again(session, student, enrol, show, face):
    enrol(student, 1)
    for _ in range(3):
        show(session, face(1))
    assert show(session, face(1), wait=20)["turn"] is None


def test_closing_forgets_the_strangers(session, student, enrol, show, face):
    enrol(student, 1)
    for _ in range(12):
        show(session, face(9))
    close_session(session)
    assert strangers_seen(session) == []


def test_a_drawn_face_goes_through_the_whole_check_with_the_real_models(real_engine, session, student, admin, settings):
    from attendance.enrolment import take_sample
    from attendance.services import give_consent

    give_consent(student, by=admin)
    for number, turn in enumerate([0, 0.35, -0.35, 0, 0.02]):
        take_sample(student, draw_face(turn), by=admin, now=100 + number)
    turns = [0, 0, 0, 0.1, 0.3, 0.5, 0.3, 0.1, 0]
    messages = [process_picture(session, draw_face(turn), now=200 + step / 5)["message"] for step, turn in enumerate(turns)]
    assert messages[-1] == "Marked present: Asha Verma"


def test_a_score_just_under_the_limit_never_looks_like_the_limit(session, settings):
    settings.FACE_MATCH_THRESHOLD = 0.5
    assert live.list_stranger(session, 0.4999)["score"] == 0.49
