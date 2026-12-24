"""The two commands that show how good the face matching is."""
import numpy as np
import pytest
from django.core.management import call_command

from attendance.accuracy import error_rates
from attendance.services import register_face, withdraw_consent

from .made_up import person

SAME = [0.9, 0.7, 0.5, 0.4]
DIFFERENT = [0.6, 0.3, 0.2, 0.1, 0.0]


@pytest.mark.parametrize(
    ("limit", "wrong", "missed"),
    [(0.2, 60.0, 0.0), (0.5, 20.0, 25.0), (0.6, 20.0, 50.0), (0.61, 0.0, 50.0), (1.0, 0.0, 100.0)],
)
def test_wrong_and_missed_matches_at_a_limit(limit, wrong, missed):
    """A score equal to the limit is a match, as it is in the live check."""
    assert error_rates(SAME, DIFFERENT, limit) == (pytest.approx(wrong), pytest.approx(missed))


def test_there_is_no_rate_without_scores():
    assert error_rates([], [0.4], 0.5) == (0.0, None)
    assert error_rates([0.4], [], 0.5) == (None, 100.0)


# ---------- calibrate_faces ----------


@pytest.fixture
def calibrate(db, capsys):
    def calibrate():
        call_command("calibrate_faces")
        return capsys.readouterr().out

    return calibrate


def row(text, start):
    return next(line for line in text.splitlines() if line.startswith(start)).removeprefix(start).split()


def test_calibrate_compares_each_pair_once(calibrate, student, add_student, enrol):
    enrol(student, 1)
    enrol(add_student("CS2"), 2)
    text = calibrate()
    assert "2 students" in text
    assert row(text, "Same person, looking straight")[0] == "6"  # 3 straight samples each
    assert row(text, "Same person, head turned")[0] == "14"  # the other 7 pairs of the 10
    assert row(text, "Different people")[0] == "25"
    assert float(row(text, "Same person, looking straight")[1]) > float(row(text, "Different people")[3])


def test_calibrate_counts_the_pairs_on_the_wrong_side_of_the_limit(calibrate, student, add_student, enrol, admin, settings):
    settings.FACE_MATCH_THRESHOLD = 0.5
    enrol(student, 1)
    twin = add_student("CS2")
    enrol(twin, 2)
    register_face(twin, [person(1, noise=0.3)] * 5, by=admin)  # looks like the first student
    text = calibrate()
    assert "0 of 6 pairs of the same person are below it" in text
    assert "25 of 25 pairs of different people reach it" in text


def test_calibrate_names_nobody(calibrate, student, enrol):
    enrol(student, 1)
    text = calibrate()
    assert student.roll_number not in text and student.user.name not in text


def test_calibrate_with_one_student_says_what_is_missing(calibrate, student, enrol):
    enrol(student, 1)
    text = calibrate()
    assert "at least two" in text and "nan" not in text and "None" not in text


def test_calibrate_without_faces(calibrate, student, enrol, admin):
    enrol(student, 1)
    withdraw_consent(student, by=admin)
    assert "No registered faces" in calibrate()


def test_calibrate_reports_a_file_it_can_not_read(calibrate, student, add_student, enrol, private_folder):
    face = enrol(student, 1)
    enrol(add_student("CS2"), 2)
    (private_folder / face.face_embedding_path).write_bytes(b"broken")
    text = calibrate()
    assert "1 face could not be read" in text and "1 student" in text
