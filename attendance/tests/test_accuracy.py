"""The two commands that show how good the face matching is."""
import json

import cv2
import numpy as np
import pytest
from django.core.management import CommandError, call_command

from attendance import face_engine
from attendance.accuracy import compare_photos, error_rates, read_pairs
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


# ---------- evaluate_faces ----------


@pytest.fixture
def dataset(tmp_path):
    """The same folders and files as LFW, with grey squares in place of photos."""
    home = tmp_path / "lfw_home"
    for name, shades in {"Ann_Lee": [10, 20], "Bo_Ray": [100, 110], "Cy_Fox": [200]}.items():
        folder = home / "lfw_funneled" / name
        folder.mkdir(parents=True)
        for number, shade in enumerate(shades, start=1):
            cv2.imwrite(str(folder / f"{name}_{number:04}.jpg"), np.full((250, 250, 3), shade, np.uint8))
    (home / "pairs.txt").write_text(
        "2\t2\nAnn_Lee\t1\t2\nBo_Ray\t1\t2\nAnn_Lee\t1\tBo_Ray\t2\nBo_Ray\t1\tCy_Fox\t1\n", encoding="utf-8"
    )
    return tmp_path


@pytest.fixture
def shade_engine(monkeypatch):
    """Tells people apart by the shade of the square. Shade 200 has no face."""

    class ShadeEngine:
        looked_at = 0

        def faces(self, picture):
            self.looked_at += 1
            shade = int(picture[0, 0, 0])
            if shade > 150:
                return []
            number, noise = (1, shade / 100) if shade < 50 else (2, shade / 1000)
            stranger = {"box": [0, 0, 60, 60], "embedding": person(99)}  # somebody at the edge of the photo
            return [stranger, {"box": [75, 75, 100, 100], "embedding": person(number, noise)}]

    engine = ShadeEngine()
    monkeypatch.setattr(face_engine, "get_engine", lambda: engine)
    return engine


def test_the_pairs_file_is_read_as_same_and_different(dataset):
    pairs = [(one.name, two.name, same) for one, two, same in read_pairs(dataset / "lfw_home")]
    assert pairs == [
        ("Ann_Lee_0001.jpg", "Ann_Lee_0002.jpg", True), ("Bo_Ray_0001.jpg", "Bo_Ray_0002.jpg", True),
        ("Ann_Lee_0001.jpg", "Bo_Ray_0002.jpg", False), ("Bo_Ray_0001.jpg", "Cy_Fox_0001.jpg", False),
    ]


def test_photos_without_a_face_are_counted_and_not_scored(dataset, shade_engine):
    result = compare_photos(dataset / "lfw_home", shade_engine)
    assert len(result.same) == 2 and min(result.same) > 0.8
    assert len(result.different) == 1 and max(result.different) < 0.5
    assert (result.photos, result.without_face, result.left_out) == (5, 1, 1)
    assert shade_engine.looked_at == 5  # a photo in two pairs is only read once


def test_a_missing_photo_stops_the_measurement(dataset, shade_engine):
    (dataset / "lfw_home" / "lfw_funneled" / "Ann_Lee" / "Ann_Lee_0002.jpg").unlink()
    with pytest.raises(FileNotFoundError, match="Ann_Lee_0002.jpg"):
        compare_photos(dataset / "lfw_home", shade_engine)


def test_evaluate_saves_only_numbers(dataset, shade_engine, settings, tmp_path, capsys):
    settings.FACE_MATCH_THRESHOLD = 0.5
    file = tmp_path / "out" / "face_accuracy.json"
    call_command("evaluate_faces", data=dataset, output=file)
    text = file.read_text(encoding="utf-8")
    saved = json.loads(text)
    assert "Ann" not in text and "Bo_Ray" not in text
    assert saved["same_pairs"] == 2 and saved["different_pairs"] == 1
    assert saved["photos"] == 5 and saved["photos_without_face"] == 1 and saved["pairs_left_out"] == 1
    limits = [row["limit"] for row in saved["rates"]]
    assert limits[0] == 0.2 and limits[-1] == 0.7 and limits == sorted(limits) and len(limits) == 51
    assert saved["at_our_limit"] == {"limit": 0.5, "wrong_match": 0.0, "missed_match": 0.0}
    assert saved["at_opencv_limit"]["limit"] == 0.363
    assert "1 of 5 photos" in capsys.readouterr().out


def test_evaluate_without_the_photos_says_how_to_get_them(tmp_path, shade_engine):
    with pytest.raises(CommandError, match="--download"):
        call_command("evaluate_faces", data=tmp_path, output=tmp_path / "x.json")
    assert not (tmp_path / "x.json").exists()


def test_the_photos_may_not_be_kept_in_the_project(shade_engine, settings, tmp_path):
    with pytest.raises(CommandError, match="outside the project"):
        call_command("evaluate_faces", data=settings.BASE_DIR / "private", output=tmp_path / "x.json", download=True)


def test_a_refused_download_is_explained(shade_engine, tmp_path, monkeypatch):
    lfw = pytest.importorskip("sklearn.datasets._lfw")

    def refuse(*args, **kwargs):
        raise OSError("HTTP Error 403: Forbidden")

    monkeypatch.setattr(lfw, "_fetch_remote", refuse)  # the real function runs, but nothing leaves the computer
    with pytest.raises(CommandError, match="could not be downloaded: HTTP Error 403"):
        call_command("evaluate_faces", data=tmp_path, output=tmp_path / "x.json", download=True)
