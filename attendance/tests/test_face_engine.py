import numpy as np
import pytest

from attendance.face_engine import FaceModelsMissing, get_engine, match

from .made_up import draw_face, person

LIMITS = {"threshold": 0.5, "margin": 0.05}


def test_a_face_finds_its_own_student_and_a_stranger_finds_nobody():
    gallery = np.stack([person(1), person(1, noise=0.3), person(2), person(3)])
    results = match(np.stack([person(1, noise=0.5), person(9)]), gallery, [11, 11, 22, 33], **LIMITS)
    assert results[0][0] == 11 and results[0][1] > 0.8
    assert results[1][0] is None and results[1][1] < 0.5


def test_two_students_with_nearly_the_same_score_match_nobody():
    face = person(1)
    twins = np.stack([person(1, noise=0.30), person(1, noise=0.31)])
    assert abs(np.subtract(*(twins @ face))) < 0.05
    assert match(face[None], twins, [11, 22], **LIMITS)[0][0] is None
    assert match(face[None], twins, [11, 11], **LIMITS)[0][0] == 11  # two samples of one student are fine


def test_two_faces_in_one_frame_are_never_the_same_student():
    results = match(np.stack([person(1, noise=0.4), person(1)]), np.stack([person(1), person(2)]), [11, 22], **LIMITS)
    assert [student for student, _ in results] == [None, 11]


def test_an_empty_gallery_and_no_faces_both_work():
    nobody = np.empty((0, 128), np.float32)
    assert match(person(1)[None], nobody, [], **LIMITS) == [(None, 0.0)]
    assert match(nobody, person(1)[None], [11], **LIMITS) == []


def test_the_engine_finds_a_drawn_face_and_which_way_it_turns(real_engine):
    front, left, right = (real_engine.faces(draw_face(turn)) for turn in (0, 0.5, -0.5))
    assert [len(faces) for faces in (front, left, right)] == [1, 1, 1]
    assert front[0]["score"] > 0.9 and abs(front[0]["yaw"]) < 0.12
    assert left[0]["yaw"] > 0.25 and right[0]["yaw"] < -0.25
    assert np.isclose(np.linalg.norm(front[0]["embedding"]), 1)
    assert front[0]["embedding"] @ left[0]["embedding"] > 0.5


def test_the_engine_finds_two_faces_and_none(real_engine):
    two = draw_face(width=120, centre=(480, 240), frame=draw_face(width=120, centre=(160, 240)))
    assert len(real_engine.faces(two)) == 2
    assert real_engine.faces(np.full((480, 640, 3), 128, np.uint8)) == []


def test_missing_models_say_what_to_run():
    get_engine.cache_clear()
    with pytest.raises(FaceModelsMissing, match="download_models"):
        get_engine()
