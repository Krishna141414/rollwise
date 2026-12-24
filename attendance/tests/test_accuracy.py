"""The commands that show how good the face matching is."""
import json
import random

import cv2
import numpy as np
import pytest
from django.core.management import CommandError, call_command

from attendance import face_engine
from attendance.accuracy import class_test, compare_photos, error_rates, odd_photos, read_pairs, read_people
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


# ---------- evaluate_class ----------


def photos_of(number: int, count: int = 10, noise: float = 0.0) -> np.ndarray:
    return np.array([person(number, noise)] * count)


def test_a_class_test_counts_strangers_and_own_students_separately():
    """40 people who look nothing alike: 20 in the class, 20 strangers, 10 photos each."""
    people = [photos_of(number) for number in range(40)]
    result = class_test(people, [0.0, 0.5], margin=0.05, splits=3, rng=random.Random(1))
    assert (result.stranger_tries, result.own_tries) == (3 * 20 * 10, 3 * 20 * 5)
    at_zero, at_half = result.rates
    assert at_zero["limit"] == 0.0 and at_zero["strangers_accepted"] > 0  # no limit lets some of them in
    assert at_half == {"limit": 0.5, "strangers_accepted": 0, "own_missed": 0, "own_as_someone_else": 0}


def test_a_class_test_uses_the_margin_of_live_attendance():
    """Everyone looks the same, so nobody is clearly ahead and nobody may be accepted."""
    people = [photos_of(1) for _ in range(40)]
    without, with_margin = (
        class_test(people, [0.5], margin=margin, splits=1, rng=random.Random(1)).rates[0] for margin in (0.0, 0.05)
    )
    assert without["strangers_accepted"] == 200 and without["own_as_someone_else"] > 0
    assert with_margin == {"limit": 0.5, "strangers_accepted": 0, "own_missed": 100, "own_as_someone_else": 0}


def test_a_class_test_gives_the_same_result_again():
    people = [photos_of(number, noise=0.6) for number in range(45)]
    first, second = (class_test(people, [0.1], margin=0.0, splits=2, rng=random.Random(1)) for _ in range(2))
    assert first == second


def test_a_photo_that_only_matches_someone_else_is_counted():
    """It may be in the wrong folder. The test still uses it, because only a person could tell."""
    first, second = photos_of(1), photos_of(2)
    assert odd_photos([first, second], 0.5) == 0
    first[3] = second[0]
    assert odd_photos([first, second], 0.5) == 1


def test_people_with_too_few_photos_are_left_out(tmp_path):
    for name, count in {"one": 10, "two": 9, "three": 12}.items():
        (tmp_path / name).mkdir()
        for number in range(1, count + 1):
            (tmp_path / name / f"{number}.pgm").write_bytes(b"")
    (tmp_path / "README.txt").write_text("not a person")
    people = read_people(tmp_path)
    assert [len(photos) for photos in people] == [10, 10]
    assert [photo.stem for photo in people[0]] == [str(number) for number in range(1, 11)]  # 10 comes after 9


@pytest.fixture
def people_folder(tmp_path):
    """The folders of the AT&T faces: one per person with ten photos. Each person is a shade of grey here."""
    folder = tmp_path / "faces"
    for number in range(41):
        (folder / f"s{number}").mkdir(parents=True)
        for photo in range(1, 11):
            cv2.imwrite(str(folder / f"s{number}" / f"{photo}.pgm"), np.full((8, 8), number * 5, np.uint8))
    return folder


@pytest.fixture
def grey_engine(monkeypatch):
    """Everyone is easy to tell apart. The last person has no face in any photo."""

    class GreyEngine:
        def faces(self, picture):
            number = int(picture[0, 0, 0]) // 5
            return [] if number == 40 else [{"box": [0, 0, 8, 8], "embedding": person(number)}]

    monkeypatch.setattr(face_engine, "get_engine", GreyEngine)


def test_the_class_command_saves_only_numbers(people_folder, grey_engine, settings, tmp_path, capsys):
    settings.FACE_MATCH_THRESHOLD, settings.FACE_MATCH_MARGIN = 0.5, 0.05
    file = tmp_path / "out" / "class_test.json"
    call_command("evaluate_class", data=people_folder, dataset="Grey squares", output=file)
    saved = json.loads(file.read_text(encoding="utf-8"))
    assert saved["dataset"] == "Grey squares" and saved["people"] == 40
    assert saved["photos"] == 410 and saved["photos_without_face"] == 10
    assert saved["photos_like_someone_else"] == 0
    assert (saved["class_size"], saved["samples_each"], saved["splits"], saved["margin"]) == (20, 5, 30, 0.05)
    assert (saved["stranger_tries"], saved["own_tries"]) == (6000, 3000)
    assert [row["limit"] for row in saved["rates"]] == [0.363, 0.4, 0.45, 0.5, 0.55]
    assert str(people_folder) not in file.read_text(encoding="utf-8")
    assert "6,000" in capsys.readouterr().out


@pytest.mark.parametrize(("people", "message"), [(0, "one folder per person"), (39, "at least 40 people")])
def test_the_class_command_says_what_is_missing(people, message, grey_engine, tmp_path):
    folder = tmp_path / "faces"
    folder.mkdir()
    for number in range(people):
        (folder / f"s{number}").mkdir()
        for photo in range(10):
            cv2.imwrite(str(folder / f"s{number}" / f"{photo}.pgm"), np.full((8, 8), number * 5, np.uint8))
    with pytest.raises(CommandError, match=message):
        call_command("evaluate_class", data=folder, dataset="Grey squares", output=tmp_path / "x.json")
    assert not (tmp_path / "x.json").exists()


def test_the_class_command_refuses_photos_in_the_project(grey_engine, settings, tmp_path):
    with pytest.raises(CommandError, match="outside the project"):
        call_command("evaluate_class", data=settings.BASE_DIR / "private", dataset="x", output=tmp_path / "x.json")
