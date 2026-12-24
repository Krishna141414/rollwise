import datetime

import pytest

from papers.models import Question, QuestionPaper
from papers.services import approve_paper, fingerprint, paper_content, save_draft

PATTERN = {
    "sections": [
        {"name": "A", "type": "Short", "count": 4, "marks_each": 2},
        {"name": "B", "type": "Long", "count": 2, "marks_each": 10},
    ],
    "units": [1, 2],
    "difficulty": {"Easy": 50, "Medium": 50, "Hard": 0},
    "skip_recent_papers": 0,
}


@pytest.fixture(autouse=True)
def private_folder(settings, tmp_path):
    """No test may write into the real folder with approved papers."""
    settings.PRIVATE_DIR = tmp_path
    return tmp_path


@pytest.fixture
def add_question(subject):
    def add(text="What is a stack?", **changes):
        details = {
            "subject": subject, "unit_number": 1, "question_type": "Short", "difficulty": "Easy", "marks": 2,
            "course_outcome": "CO1", "bloom_level": 1,
        }
        return Question.objects.create(question_text=text, **details | changes)

    return add


@pytest.fixture
def bank(add_question):
    """In units 1 to 3: 2 easy and 2 medium short ones, and 1 easy and 1 medium long one each. 18 in all."""
    return [
        add_question(f"{kind} {level} question {number} of unit {unit}", unit_number=unit, question_type=kind,
                     difficulty=level, marks=marks, course_outcome=f"CO{unit}", bloom_level=unit)
        for unit in (1, 2, 3)
        for kind, marks, count in (("Short", 2, 2), ("Long", 10, 1))
        for level in ("Easy", "Medium")
        for number in range(1, count + 1)
    ]


@pytest.fixture
def make_draft(subject, admin):
    def make_draft(rng=None, total_marks=28, exam_name="First internal test", **pattern):
        paper = QuestionPaper(
            subject=subject, exam_name=exam_name, exam_date=datetime.date(2027, 1, 18), duration=90,
            total_marks=total_marks, pattern_json=PATTERN | pattern, created_by=admin,
        )
        return save_draft(paper, rng)

    return make_draft


@pytest.fixture
def approve(admin):
    def approve(paper, seen=None):
        return approve_paper(paper, seen=seen or fingerprint(paper_content(paper)), by=admin)

    return approve
