import random
from collections import Counter
from dataclasses import dataclass
from itertools import product

import pytest

from papers.demo_questions import DEMO_QUESTIONS
from papers.paper_generator import LEVELS, PatternError, balance, difficulty_targets, generate, generate_balanced


@dataclass(frozen=True)
class Q:
    id: int
    question_type: str
    marks: int
    difficulty: str
    unit_number: int = 1


def bank(*groups):
    """Groups are written as (type, marks, easy, medium, hard)."""
    questions = []
    for question_type, marks, *counts in groups:
        for level, count in zip(LEVELS, counts):
            questions += [Q(len(questions) + number, question_type, marks, level) for number in range(count)]
    return questions


def section(name, question_type, count, marks_each):
    return {"name": name, "type": question_type, "count": count, "marks_each": marks_each}


def total(sections):
    return sum(part["count"] * part["marks_each"] for part in sections)


MIX = {"Easy": 30, "Medium": 50, "Hard": 20}


def test_every_random_paper_follows_the_pattern_and_repeats_nothing():
    questions = bank(("Short", 2, 6, 6, 4), ("Long", 10, 3, 5, 3), ("Long", 5, 2, 3, 2))
    sections = [section("A", "Short", 6, 2), section("B", "Long", 2, 5), section("C", "Long", 2, 10)]
    papers = set()
    for seed in range(400):
        paper = generate(questions, sections, MIX, 42, random.Random(seed))
        picked = [question for _, question in paper]
        assert len({question.id for question in picked}) == len(picked) == 10
        assert sum(question.marks for question in picked) == 42
        assert Counter(question.difficulty for question in picked) == {"Easy": 3, "Medium": 5, "Hard": 2}
        assert [name for name, _ in paper] == ["A"] * 6 + ["B"] * 2 + ["C"] * 2
        for part in sections:
            assert {(q.question_type, q.marks) for name, q in paper if name == part["name"]} == {
                (part["type"], part["marks_each"])
            }
        papers.add(tuple(question.id for question in picked))
    assert len(papers) > 390


def test_two_sections_of_the_same_kind_share_no_question():
    questions = bank(("Short", 2, 3, 3, 2))
    sections = [section("A", "Short", 4, 2), section("B", "Short", 4, 2)]
    for seed in range(100):
        paper = generate(questions, sections, {"Easy": 38, "Medium": 37, "Hard": 25}, 16, random.Random(seed))
        assert len({question.id for _, question in paper}) == 8


@pytest.mark.parametrize(
    ("sections", "percent", "marks", "message"),
    [
        ([section("A", "Short", 5, 2)], MIX, 20, "Sections add up to 10 marks, but the paper is set to 20."),
        ([section("A", "Long", 4, 10)], MIX, 40, "Need 4 Long questions of 10 marks, but only 2 are available."),
        ([section("A", "Short", 4, 2)], {"Easy": 0, "Medium": 0, "Hard": 100}, 8, "0 Easy, 0 Medium, 4 Hard"),
        ([section("A", "Short", 4, 2)], {"Easy": 50, "Medium": 40, "Hard": 20}, 8, "must add up to 100"),
    ],
)
def test_each_mistake_has_its_own_message(sections, percent, marks, message):
    questions = bank(("Short", 2, 3, 3, 1), ("Long", 10, 1, 1, 0))
    with pytest.raises(PatternError, match=message):
        generate(questions, sections, percent, marks)


@pytest.mark.parametrize(
    ("count", "percent", "expected"),
    [(10, (30, 50, 20), (3, 5, 2)), (7, (30, 50, 20), (2, 4, 1)), (1, (34, 33, 33), (1, 0, 0)), (3, (0, 0, 100), (0, 0, 3))],
)
def test_the_largest_remainders_get_the_extra_question(count, percent, expected):
    assert tuple(difficulty_targets(count, dict(zip(LEVELS, percent))).values()) == expected


def test_not_possible_is_only_said_when_a_full_search_agrees():
    """Counts every split of the levels over the pools, which is slow but can't miss one."""
    rng, answers = random.Random(6), Counter()
    for _ in range(300):
        groups = [("Short", 2), ("Long", 5), ("Long", 10)][: rng.randint(1, 3)]
        questions = bank(*((*group, *(rng.randint(0, 3) for _ in LEVELS)) for group in groups))
        sections = [section(name, *group[:1], rng.randint(1, 4), group[1]) for name, group in zip("ABC", groups)]
        easy = rng.randrange(0, 101, 10)
        medium = rng.randrange(0, 101 - easy, 10) if easy < 100 else 0
        percent = {"Easy": easy, "Medium": medium, "Hard": 100 - easy - medium}
        target = tuple(difficulty_targets(sum(part["count"] for part in sections), percent).values())
        have = Counter((q.question_type, q.marks, q.difficulty) for q in questions)
        per_section = [
            [
                split for split in product(*(range(have[part["type"], part["marks_each"], level] + 1) for level in LEVELS))
                if sum(split) == part["count"]
            ]
            for part in sections
        ]
        possible = any(tuple(map(sum, zip(*splits))) == target for splits in product(*per_section))
        try:
            generate(questions, sections, percent, total(sections), rng)
        except PatternError:
            assert not possible
        else:
            assert possible
        answers[possible] += 1
    assert min(answers[True], answers[False]) > 40


# ---------- Sharing the marks over the units ----------


EXAM = [section("A", "Short", 5, 2), section("B", "Long", 4, 5), section("C", "Long", 2, 10)]
EXAM_MIX = {"Easy": 40, "Medium": 40, "Hard": 20}
ALL_EASY = {"Easy": 100, "Medium": 0, "Hard": 0}


def demo_bank(code):
    return [
        Q(unit * 100 + number, question_type, marks, level, unit)
        for unit, questions in DEMO_QUESTIONS[code].items()
        for number, (question_type, marks, level, *_) in enumerate(questions)
    ]


def marks_per_unit(paper):
    marks = Counter()
    for _, question in paper:
        marks[question.unit_number] += question.marks
    return marks


@pytest.mark.parametrize("code", DEMO_QUESTIONS)
@pytest.mark.parametrize("seeds", [range(start, start + 50) for start in range(0, 200, 50)], ids=lambda seeds: f"from {seeds[0]}")
def test_no_unit_is_missed_and_none_has_most_of_the_marks(code, seeds):
    questions, papers = demo_bank(code), set()
    assert len({question.id for question in questions}) == len(questions)
    for seed in seeds:
        paper = generate_balanced(questions, EXAM, EXAM_MIX, 50, [1, 2, 3, 4, 5], random.Random(seed))
        marks = marks_per_unit(paper)
        assert set(marks) == {1, 2, 3, 4, 5} and max(marks.values()) <= 20
        # Every older rule still holds for the paper that was kept.
        picked = [question for _, question in paper]
        assert len({question.id for question in picked}) == 11 and sum(marks.values()) == 50
        assert Counter(question.difficulty for question in picked) == difficulty_targets(11, EXAM_MIX)
        assert [name for name, _ in paper] == list("AAAAABBBBCC")
        papers.add(frozenset(question.id for question in picked))
    assert len(papers) > 45


def test_a_unit_without_a_fitting_question_still_gives_a_paper():
    questions = [question for question in demo_bank("CS301") if question.unit_number != 4]
    paper = generate_balanced(questions, EXAM, EXAM_MIX, 50, [1, 2, 3, 4, 5], random.Random(1))
    assert set(marks_per_unit(paper)) == {1, 2, 3, 5}


def test_covering_a_unit_comes_before_equal_marks():
    def paper(*parts):
        return [("A", Q(number, "Short", marks, "Easy", unit)) for number, (unit, marks) in enumerate(parts)]

    covers_all, more_equal, best = paper((1, 20), (2, 2), (3, 2)), paper((1, 12), (2, 12)), paper((1, 8), (2, 8), (3, 8))
    assert balance(best, [1, 2, 3]) < balance(covers_all, [1, 2, 3]) < balance(more_equal, [1, 2, 3])
    questions = [Q(1, "Short", 2, "Easy", 1), Q(2, "Short", 2, "Easy", 1), Q(3, "Short", 2, "Easy", 2)]
    for seed in range(20):
        kept = generate_balanced(questions, [section("A", "Short", 2, 2)], ALL_EASY, 4, [1, 2], random.Random(seed))
        assert set(marks_per_unit(kept)) == {1, 2}


def test_the_same_messages_come_through():
    for sections, total_marks, message in (
        (EXAM, 60, "Sections add up to 50 marks, but the paper is set to 60."),
        ([section("A", "Long", 99, 10)], 990, "Need 99 Long questions of 10 marks"),
    ):
        with pytest.raises(PatternError, match=message):
            generate_balanced(demo_bank("CS301"), sections, EXAM_MIX, total_marks, [1, 2, 3, 4, 5])
