"""How it works: the steps name real code, and the page only reads."""
import ast
import json
import re
from importlib import import_module
from inspect import getsource, getsourcefile, unwrap
from pathlib import Path

import pytest
from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.urls import reverse

from attendance.live import FAILED
from core import how_it_works
from core.how_it_works import example_paper, face_steps, paper_steps
from core.models import Status
from papers.models import Question
from papers.paper_generator import balance
from papers.services import approve_paper, fingerprint, paper_content, save_draft

from .snapshot import every_row

pytestmark = pytest.mark.django_db
ROOT = Path(__file__).resolve().parents[2]
FACE, PAPER, ACCURACY = "how_it_works", "how_it_works_paper", "how_it_works_accuracy"


@pytest.fixture(autouse=True)
def private_folder(settings, tmp_path):
    settings.PRIVATE_DIR = tmp_path


@pytest.fixture
def bank(subject):
    """In units 1 to 4: 6 short, 3 long of 5 marks and 2 long of 10 for each level."""
    return Question.objects.bulk_create(
        Question(
            subject=subject, unit_number=unit, question_type=kind, marks=marks, difficulty=level,
            question_text=f"{kind} {level} question {number} for {marks} marks, unit {unit}",
        )
        for unit in (1, 2, 3, 4)
        for kind, marks, count in (("Short", 2, 6), ("Long", 5, 3), ("Long", 10, 2))
        for level in ("Easy", "Medium", "Hard")
        for number in range(count)
    )


@pytest.fixture
def page(client, admin):
    client.force_login(admin)

    def page(name):
        response = client.get(reverse(name))
        assert response.status_code == 200
        return response.content.decode()

    return page


# ---------- The steps match the code ----------


def test_every_step_names_code_that_exists(bank):
    steps = [*face_steps(), *paper_steps(example_paper())]
    assert all(step.sources for step in steps)
    for source in {source for step in steps for source in step.sources}:
        file = ROOT / source.path
        assert file.exists(), source
        if file.suffix == ".js":
            *owner, name = source.name.split(".")
            text = file.read_text(encoding="utf-8")
            assert re.search(rf"^\s*(async |export |function )*{name}\(", text, re.MULTILINE), source
            assert not owner or f"class {owner[0]}" in text, source
            continue
        found = import_module(source.path.removesuffix(".py").replace("/", "."))
        for part in source.name.split("."):
            found = unwrap(getattr(found, part))  # past a cache around it
        assert Path(getsourcefile(found)) == file, f"{source} is defined somewhere else"
        assert not source.calls or source.calls in calls_in(found), f"{source.name} doesn't call {source.calls}"


def calls_in(found) -> set[str]:
    tree = ast.parse(re.sub(r"^\s+", "", getsource(found), count=1))
    called = [node.func for node in ast.walk(tree) if isinstance(node, ast.Call)]
    return {func.attr if isinstance(func, ast.Attribute) else getattr(func, "id", "") for func in called}


def test_the_face_steps_use_the_limits_that_are_set(settings):
    settings.FACE_MATCH_THRESHOLD, settings.FACE_MATCH_MARGIN, settings.FACE_TURN_THRESHOLD = 0.61, 0.07, 0.43
    text = " ".join(step.text for step in face_steps())
    assert "0.61" in text and "0.07" in text and "0.43" in text


def test_the_face_steps_include_the_turned_face_and_every_failure(page):
    keys = [step.key for step in face_steps()]
    assert keys.index("turn") < keys.index("turned-match") < keys.index("present") < keys.index("failed")
    html = page(FACE).replace("&#x27;", "'")
    assert all(reason in html for reason in FAILED.values())
    assert "by hand" in html and "video" in html


# ---------- The example paper ----------


def test_the_example_follows_its_own_pattern(bank):
    example = example_paper()
    assert example.total == 132 and example.in_units == 99 and example.skipped == 0
    questions = [question for section in example.sections for question in section["questions"]]
    assert sum(question.marks for question in questions) == example.total_marks == 30
    assert {question.unit_number for question in questions} <= {1, 2, 3}
    assert [(target["name"], target["count"]) for target in example.targets] == [("Easy", 3), ("Medium", 3), ("Hard", 2)]
    tiles = [tile for row in example.rows for tile in row["tiles"]]
    assert sum(tile["is_first"] for tile in tiles) == sum(bool(tile["slot"]) for tile in tiles) == 8
    assert sum(row["first_marks"] for row in example.rows) == sum(row["best_marks"] for row in example.rows) == 30


def test_the_example_is_the_best_of_many(bank, monkeypatch):
    seen = []

    def watched(paper, units):
        seen.append(balance(paper, units))
        return seen[-1]

    monkeypatch.setattr("papers.paper_generator.balance", watched)
    example = example_paper()
    marks = [row["best_marks"] for row in example.rows if row["is_chosen"]]
    assert len(seen) == 200
    assert (marks.count(0), sum(mark**2 for mark in marks)) == min(seen)


def test_the_example_leaves_out_questions_of_the_last_papers(bank, admin):
    earlier = example_paper().paper
    earlier.created_by = admin
    earlier = save_draft(earlier)
    approve_paper(earlier, seen=fingerprint(paper_content(earlier)), by=admin)
    used = set(earlier.items.values_list("question_id", flat=True))
    example = example_paper()
    assert example.skipped == len(used) == 8
    tiles = {tile["id"]: tile for row in example.rows for tile in row["tiles"]}
    assert {pk for pk, tile in tiles.items() if tile["state"] == "recent"} == used
    assert not any(tiles[pk]["slot"] or tiles[pk]["is_first"] for pk in used)


def test_an_inactive_question_is_shown_but_not_used(bank):
    Question.objects.filter(pk=bank[0].pk).update(status=Status.INACTIVE)
    example = example_paper()
    assert example.in_units == 98
    assert next(tile for tile in example.rows[0]["tiles"] if tile["id"] == bank[0].pk)["state"] == "off"


def test_a_big_bank_shows_some_of_its_questions_and_counts_all(subject, bank):
    Question.objects.bulk_create(
        Question(subject=subject, unit_number=1, question_type="Short", marks=2, difficulty="Easy", question_text=f"More {number}")
        for number in range(300)
    )
    example = example_paper()
    assert example.total == 432
    assert len(example.rows[0]["tiles"]) <= how_it_works.MOST_TILES + 16
    assert example.rows[0]["hidden"] == 333 - len(example.rows[0]["tiles"])
    assert sum(bool(tile["slot"]) for row in example.rows for tile in row["tiles"]) == 8


@pytest.mark.parametrize("name", [FACE, PAPER, ACCURACY])
def test_opening_a_tab_only_reads(name, page, bank):
    before = every_row()
    with CaptureQueriesContext(connection) as queries:
        page(name)
    assert every_row() == before
    assert {query["sql"].split()[0] for query in queries} == {"SELECT"}


def test_an_empty_bank_gets_a_helpful_message(page):
    html = page(PAPER)
    assert "The question bank is empty" in html and reverse("question_add") in html
    assert "data-player" not in html


def test_a_small_bank_says_what_the_example_needs(page, bank):
    Question.objects.exclude(question_type="Short").delete()
    html = page(PAPER)
    assert "needs more questions" in html and "data-player" not in html


# ---------- The tabs ----------


def test_a_link_opens_each_tab(page):
    for name, label in ((FACE, "Face attendance"), (PAPER, "Question paper"), (ACCURACY, "Face accuracy")):
        assert re.search(r'<a href="[^"]+" aria-current="page">([^<]+)</a>', page(name))[1] == label


def test_the_sidebar_marks_the_page_on_every_tab(page):
    for name in (FACE, PAPER, ACCURACY):
        assert re.search(r'aria-current="page"><i[^>]*></i>How it works', page(name))


# ---------- Face accuracy ----------


def test_the_accuracy_tab_shows_what_the_commands_saved(page, settings, tmp_path, monkeypatch):
    monkeypatch.setattr(how_it_works, "EVALUATION", tmp_path)
    rate = {"wrong_match": 12.5, "missed_match": 23.45}
    (tmp_path / "face_accuracy.json").write_text(json.dumps({
        "dataset": "LFW", "measured_on": "2026-12-24", "same_pairs": 200, "different_pairs": 80,
        "at_our_limit": {"limit": 0.5, **rate}, "at_opencv_limit": {"limit": 0.363, **rate},
        "rates": [{"limit": limit, **rate} for limit in (0.4, 0.45, 0.5)],
    }))
    (tmp_path / "class_test.json").write_text(json.dumps({
        "dataset": "Some other faces", "measured_on": "2026-12-23", "people": 44, "photos": 440, "class_size": 20, "splits": 30,
        "photos_like_someone_else": 3, "stranger_tries": 5987, "own_tries": 2991,
        "rates": [
            {"limit": 0.45, "strangers_accepted": 71, "own_missed": 5, "own_as_someone_else": 0},
            {"limit": 0.5, "strangers_accepted": 17, "own_missed": 9, "own_as_someone_else": 0},
        ],
    }))
    html = page(ACCURACY)
    assert "12.50%" in html and "23.45%" in html
    assert "Some other faces" in html and "5,987" in html and ">71<" in html and ">17<" in html
    assert "23 Dec 2026" in html
    assert "0.50 (ours)" in html and "0.363 (OpenCV" in html


def test_noted_numbers_are_the_ones_in_the_progress_file(page):
    """They were not made by a command, so the page says where they come from."""
    noted = how_it_works.NOTED_CLASS_TEST
    (line,) = [line for line in (ROOT / "docs" / "PROGRESS.md").read_text(encoding="utf-8").splitlines() if noted["dataset"] in line and line.startswith("| Strangers")]
    assert f"{noted['tries']:,} tries" in line and f"0.45: {noted['accepted_at_45']} accepted" in line and "0.50: none accepted" in line
    html = page(ACCURACY)
    assert "docs/PROGRESS.md" in html and "98" in html and "6,000" in html
    assert "not made by the command" in html


def test_noted_numbers_go_once_the_command_measured_the_same_faces(page, tmp_path, monkeypatch):
    saved = json.loads((how_it_works.EVALUATION / "class_test.json").read_text(encoding="utf-8"))
    monkeypatch.setattr(how_it_works, "EVALUATION", tmp_path)
    (tmp_path / "class_test.json").write_text(json.dumps(saved | {"dataset": "AT&T faces"}))
    assert "not made by the command" not in page(ACCURACY)


def test_without_the_files_the_tab_says_which_command_makes_them(page, tmp_path, monkeypatch):
    monkeypatch.setattr(how_it_works, "EVALUATION", tmp_path)
    html = page(ACCURACY)
    assert "evaluate_faces" in html and "evaluate_class" in html and "<canvas" not in html


def test_the_limits_are_said_plainly(page):
    html = page(ACCURACY)
    assert "7.67%" in html and "not our students" in html and "video" in html
