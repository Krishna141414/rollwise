"""The rules around question papers: which questions may be picked, drafts, and what approving freezes."""
import hashlib
import json
import random
import uuid
from collections import Counter
from collections.abc import Iterable
from pathlib import Path

from django.conf import settings
from django.db import transaction
from django.db.models import Count, ProtectedError
from django.utils import timezone

from academics.models import Subject
from accounts.models import User
from core.models import AuditLog, Status
from core.services import record_audit

from .models import Question, QuestionPaper, QuestionPaperItem
from .paper_generator import LEVELS, PatternError, difficulty_targets, generate_balanced
from .paper_pdf import build_paper

APPROVED = QuestionPaper.State.APPROVED
ALREADY_APPROVED = "This paper is already approved, so it can't be changed or deleted."


class PaperError(Exception):
    """The message is safe to show."""


# ---------- Picking questions ----------


def recent_papers(subject: Subject, count: int) -> list[int]:
    """The ids of the last approved papers, the newest first. Drafts don't count."""
    papers = QuestionPaper.objects.filter(subject=subject, status=APPROVED).order_by("-approved_date", "-pk")
    return list(papers.values_list("pk", flat=True)[:count])


def questions_to_pick_from(paper: QuestionPaper) -> tuple[list[Question], set[int]]:
    """The active questions of the chosen units, and the ids of those that recent papers used."""
    pattern = paper.pattern_json
    recent = QuestionPaperItem.objects.filter(
        question_paper__in=recent_papers(paper.subject, pattern["skip_recent_papers"])
    )
    fitting = Question.objects.filter(subject=paper.subject, status=Status.ACTIVE, unit_number__in=pattern["units"])
    return list(fitting), set(recent.values_list("question_id", flat=True))


def pick_questions(paper: QuestionPaper, rng: random.Random | None = None) -> list[tuple[str, Question]]:
    pattern = paper.pattern_json
    questions, used = questions_to_pick_from(paper)

    def pick(questions: Iterable[Question]):
        return generate_balanced(
            questions, pattern["sections"], pattern["difficulty"], paper.total_marks, pattern["units"], rng
        )

    try:
        return pick(question for question in questions if question.pk not in used)
    except PatternError as error:
        try:
            pick(questions)
        except PatternError as without_skipping:
            raise PaperError(str(without_skipping)) from None
        skipped = sum(question.pk in used for question in questions)
        raise PaperError(
            f"{error} {skipped} question{'s' if skipped > 1 else ''} from the last "
            f"{describe_count(pattern['skip_recent_papers'], 'approved paper')} were left out. "
            "Skip fewer papers to use them again."
        ) from None


def describe_count(count: int, noun: str) -> str:
    return noun if count == 1 else f"{count} {noun}s"


# ---------- Drafts ----------


def locked(paper: QuestionPaper) -> QuestionPaper:
    """Reads the paper again inside the transaction. Every change goes through here, so an approved one can't change."""
    paper = QuestionPaper.objects.select_for_update().select_related("subject__course").filter(pk=paper.pk).first()
    if not paper:
        raise PaperError("This draft was deleted.")
    if paper.status == APPROVED:
        raise PaperError(ALREADY_APPROVED)
    return paper


@transaction.atomic
def save_draft(paper: QuestionPaper, rng: random.Random | None = None) -> QuestionPaper:
    """Picks the questions and saves them with the paper. An existing draft gets new ones."""
    if paper.pk:
        locked(paper)
    picked = pick_questions(paper, rng)
    paper.save()
    paper.items.all().delete()
    QuestionPaperItem.objects.bulk_create(
        QuestionPaperItem(question_paper=paper, question=question, question_order=order, section_name=section)
        for order, (section, question) in enumerate(picked, start=1)
    )
    return paper


@transaction.atomic
def regenerate_paper(paper: QuestionPaper, rng: random.Random | None = None) -> QuestionPaper:
    return save_draft(locked(paper), rng)


@transaction.atomic
def delete_draft(paper: QuestionPaper, *, by: User) -> None:
    paper = locked(paper)
    record_audit(by, AuditLog.Action.PAPER_DELETED, paper, old=describe_for_audit(paper))
    paper.items.all().delete()
    paper.delete()


def describe_for_audit(paper: QuestionPaper) -> dict:
    return {"exam": paper.exam_name, "subject": str(paper.subject), "marks": paper.total_marks}


# ---------- What is on the paper ----------


def paper_content(paper: QuestionPaper) -> dict:
    """Everything the page and the PDF show. For an approved paper it is the copy from that day."""
    if paper.approved_copy:
        return paper.approved_copy
    subject, items = paper.subject, list(paper.items.select_related("question"))
    sections = []
    for section in paper.pattern_json["sections"]:
        questions = [
            {
                "number": item.question_order, "text": item.question.question_text, "marks": item.question.marks,
                "outcome": item.question.course_outcome, "level": item.question.bloom_level,
                "unit": item.question.unit_number, "difficulty": item.question.difficulty,
            }
            for item in items if item.section_name == section["name"]
        ]
        sections.append(section | {"marks": section["count"] * section["marks_each"], "questions": questions})
    return {
        "college": settings.BRAND_NAME, "exam_name": paper.exam_name, "course": subject.course.course_name,
        "semester": subject.semester, "subject_code": subject.subject_code, "subject_name": subject.subject_name,
        "exam_date": f"{paper.exam_date.day} {paper.exam_date:%B %Y}", "duration": describe_duration(paper.duration),
        "total_marks": paper.total_marks, "sections": sections,
        "has_tags": all(item.question.course_outcome and item.question.bloom_level for item in items),
    }


def describe_duration(minutes: int) -> str:
    parts = [(minutes // 60, "hour"), (minutes % 60, "minute")]
    return " ".join(f"{count} {word}{'' if count == 1 else 's'}" for count, word in parts if count)


def fingerprint(content: dict) -> str:
    """Goes into the approve form, so nobody approves something other than what is on their screen."""
    return hashlib.sha256(json.dumps(content, sort_keys=True).encode()).hexdigest()


def summarise(paper: QuestionPaper) -> dict:
    """For the Admin beside the paper. None of it is printed."""
    questions = [question for section in paper_content(paper)["sections"] for question in section["questions"]]
    outcomes, levels = Counter(), Counter()
    for question in questions:
        outcomes[question["outcome"]] += question["marks"]
        levels[question["level"]] += question["marks"]
    units, difficulty = Counter(question["unit"] for question in questions), Counter(q["difficulty"] for q in questions)
    chosen = paper.pattern_json["units"]
    return {
        "difficulty": [{"name": level, "count": difficulty[level]} for level in LEVELS],
        "units": [{"name": f"Unit {unit}", "count": units[unit]} for unit in chosen],
        "empty_units": [unit for unit in chosen if not units[unit]],
        "outcomes": [{"name": name or "Not set", "marks": marks} for name, marks in sorted(outcomes.items())],
        "levels": [
            {"name": f"L{level} {Question.BloomLevel(level).label}" if level else "Not set", "marks": marks}
            for level, marks in sorted(levels.items(), key=lambda entry: entry[0] or 0)
        ],
    }


def problem_with(paper: QuestionPaper) -> str:
    """A question can be edited after it was picked. Then the draft may break its own pattern."""
    pattern, difficulty = paper.pattern_json, Counter()
    sections = {section["name"]: section for section in pattern["sections"]}
    for item in paper.items.select_related("question"):
        question, section = item.question, sections[item.section_name]
        difficulty[question.difficulty] += 1
        if (
            question.status != Status.ACTIVE or question.subject_id != paper.subject_id
            or question.unit_number not in pattern["units"]
            or (question.question_type, question.marks) != (section["type"], section["marks_each"])
        ):
            return f"Question {item.question_order} was changed after it was picked and doesn't fit any more. Regenerate the paper."
    if difficulty != Counter(difficulty_targets(difficulty.total(), pattern["difficulty"])):
        return "The difficulty of a question was changed after it was picked, so the mix is wrong now. Regenerate the paper."
    return ""


# ---------- Approving ----------


def approve_paper(paper: QuestionPaper, *, seen: str, by: User) -> QuestionPaper:
    """Freezes the paper and makes its PDF. `seen` is the fingerprint of the paper on the Admin's screen."""
    file_name = f"{uuid.uuid4()}.pdf"
    try:
        with transaction.atomic():
            paper = locked(paper)
            content = paper_content(paper)
            if fingerprint(content) != seen:
                raise PaperError("This paper changed while this page was open. Read it again, then approve it.")
            if problem := problem_with(paper):
                raise PaperError(problem)
            paper.approved_copy, paper.generated_file = content, file_name
            paper.status, paper.approved_date = APPROVED, timezone.now()
            paper.save()
            write_file(paper)
            record_audit(by, AuditLog.Action.PAPER_APPROVED, paper, new=describe_for_audit(paper))
    except Exception:
        (papers_folder() / file_name).unlink(missing_ok=True)
        raise
    return paper


def papers_folder() -> Path:
    return settings.PRIVATE_DIR / "papers"


def write_file(paper: QuestionPaper) -> None:
    papers_folder().mkdir(parents=True, exist_ok=True)
    (papers_folder() / paper.generated_file).write_bytes(build_paper(paper.approved_copy))


def paper_file(paper: QuestionPaper) -> Path:
    """The PDF of an approved paper. If the file was lost, the approved copy makes the same one again."""
    path = papers_folder() / paper.generated_file
    if not path.exists():
        write_file(paper)
    return path


# ---------- The question bank ----------


def delete_question(question: Question) -> None:
    try:
        question.delete()
    except ProtectedError:
        raise PaperError("This question is used in a paper, so it can't be deleted. Deactivate it instead.") from None


def coverage_map(questions) -> list[dict]:
    """How many active questions each unit has for each difficulty. Units without any are listed too."""
    counts = Counter(dict(
        ((unit, level), count) for unit, level, count in
        questions.filter(status=Status.ACTIVE).order_by().values_list("unit_number", "difficulty").annotate(Count("pk"))
    ))
    last = max([USUAL_UNITS, *(unit for unit, _ in counts)])
    return [
        {"unit": unit, "cells": [{"difficulty": level, "count": counts[unit, level]} for level in LEVELS],
         "total": sum(counts[unit, level] for level in LEVELS)}
        for unit in range(1, last + 1)
    ]


# A syllabus usually has five units, so a missing one shows up in the map.
USUAL_UNITS = 5
# The most recent papers an Admin can choose to skip.
MOST_SKIPPED = 5


def question_stock(subject: Subject) -> list[dict]:
    """The active questions in groups, so the paper form can count matches while someone types.

    `recent` says in which of the last approved papers a question was: 1 for the newest, 0 for none.
    """
    papers = recent_papers(subject, MOST_SKIPPED)
    used = {}
    for paper, question in QuestionPaperItem.objects.filter(question_paper__in=papers).values_list("question_paper", "question"):
        used[question] = min(used.get(question, MOST_SKIPPED), papers.index(paper) + 1)
    questions = Question.objects.filter(subject=subject, status=Status.ACTIVE).order_by("unit_number", "marks", "pk")
    groups = Counter(
        (question.unit_number, question.question_type, question.marks, question.difficulty, used.get(question.pk, 0))
        for question in questions
    )
    names = ("unit", "type", "marks", "difficulty", "recent")
    return [dict(zip(names, group), count=count) for group, count in groups.items()]
