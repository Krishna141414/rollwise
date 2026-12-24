import random

import pytest

from academics.models import Subject
from core.models import AuditLog
from papers.models import Question, QuestionPaper
from papers.services import (
    PaperError, approve_paper, delete_draft, delete_question, fingerprint, paper_content, paper_file, problem_with, regenerate_paper,
    save_draft, summarise,
)

pytestmark = pytest.mark.django_db


def ids(paper):
    return list(paper.items.values_list("question_id", flat=True))


def texts(content):
    return [question["text"] for section in content["sections"] for question in section["questions"]]


# ---------- Picking ----------


def test_a_draft_follows_its_pattern(bank, make_draft):
    paper = make_draft()
    items = list(paper.items.select_related("question"))
    assert paper.status == "Draft" and not paper.generated_file
    assert [item.question_order for item in items] == [1, 2, 3, 4, 5, 6]
    assert [item.section_name for item in items] == list("AAAABB")
    assert sum(item.question.marks for item in items) == 28 and len({item.question_id for item in items}) == 6


def test_inactive_questions_other_units_and_other_subjects_never_appear(bank, make_draft, add_question, subject):
    inactive = add_question("Switched off", status="Inactive")
    other_subject = Subject.objects.create(
        course=subject.course, semester=3, subject_code="CS302", subject_name="Databases", credits=4
    )
    other = add_question("Another subject", subject=other_subject)
    seen = set()
    paper = make_draft(random.Random(1))
    for _ in range(60):
        seen |= set(ids(regenerate_paper(paper)))
    allowed = {question.pk for question in bank if question.unit_number in (1, 2)}
    assert seen == allowed and not seen & {inactive.pk, other.pk}


def test_nothing_is_saved_when_the_bank_is_too_small(bank, make_draft):
    with pytest.raises(PaperError, match="Need 2 Long questions of 10 marks, but only 0 are available"):
        make_draft(units=[7], sections=[{"name": "A", "type": "Long", "count": 2, "marks_each": 10}], total_marks=20)
    with pytest.raises(PaperError, match="Sections add up to 28 marks, but the paper is set to 30"):
        make_draft(total_marks=30)
    assert not QuestionPaper.objects.exists()


# ---------- Skipping recent questions ----------


def test_only_approved_papers_make_questions_recent(bank, make_draft, approve):
    first = make_draft(units=[1, 2, 3])
    second = make_draft(units=[1, 2, 3], skip_recent_papers=1)  # the first one is still a draft, so all are free
    approve(first)
    for _ in range(20):
        assert not set(ids(regenerate_paper(second))) & set(ids(first))


def test_a_draft_makes_nothing_recent(bank, make_draft):
    every_short = {"sections": [{"name": "A", "type": "Short", "count": 8, "marks_each": 2}], "total_marks": 16}
    make_draft(**every_short)
    make_draft(**every_short, skip_recent_papers=5)


def test_only_the_last_papers_count(bank, make_draft, approve):
    small = {"units": [1, 2, 3], "sections": [{"name": "A", "type": "Short", "count": 4, "marks_each": 2}], "total_marks": 8}
    old, middle, new = (approve(make_draft(**small, skip_recent_papers=skip)) for skip in (0, 1, 2))
    assert len({*ids(old), *ids(middle), *ids(new)}) == 12  # every short question is used now
    assert set(ids(make_draft(**small, skip_recent_papers=2))) == set(ids(old))


def test_too_few_left_after_skipping_says_how_many_were_skipped(bank, make_draft, approve):
    approve(make_draft())
    with pytest.raises(PaperError, match=r"only 4 are available. 6 questions .* last approved paper were left out"):
        make_draft(skip_recent_papers=1, sections=[{"name": "A", "type": "Short", "count": 8, "marks_each": 2}], total_marks=16)
    # Here skipping is not the reason, so it isn't blamed.
    with pytest.raises(PaperError) as error:
        make_draft(skip_recent_papers=1, sections=[{"name": "A", "type": "Short", "count": 9, "marks_each": 2}], total_marks=18)
    assert "only 8 are available" in str(error.value) and "left out" not in str(error.value)


# ---------- Approving ----------


def test_approving_makes_the_pdf_and_an_audit_row(bank, make_draft, approve, private_folder, admin):
    paper = approve(make_draft())
    assert paper.status == "Approved" and paper.approved_date
    assert paper_file(paper).read_bytes().startswith(b"%PDF") and paper_file(paper).is_relative_to(private_folder)
    row = AuditLog.objects.get()
    assert (row.action, row.target_id, row.user) == ("Question paper approved", str(paper.pk), admin)


def test_an_approved_paper_cannot_change(bank, make_draft, approve, admin):
    paper = make_draft()
    stale = QuestionPaper.objects.get(pk=paper.pk)  # loaded while it was still a draft
    approve(paper)
    before = ids(paper)
    for change in (
        lambda: regenerate_paper(stale), lambda: save_draft(stale),
        lambda: approve_paper(stale, seen=fingerprint(paper_content(stale)), by=admin),
    ):
        with pytest.raises(PaperError, match="already approved"):
            change()
    assert ids(paper) == before and AuditLog.objects.count() == 1


def test_later_edits_do_not_reach_an_approved_paper(bank, make_draft, approve, subject, settings):
    paper = approve(make_draft())
    page, pdf = paper_content(paper), paper_file(paper).read_bytes()
    Question.objects.update(
        question_text="Changed", marks=99, difficulty="Hard", unit_number=9, course_outcome="", status="Inactive"
    )
    subject.subject_name, subject.semester = "Renamed", 5
    subject.save()
    settings.BRAND_NAME = "Another College"
    again = QuestionPaper.objects.get(pk=paper.pk)
    assert paper_content(again) == page and "Changed" not in str(page)
    assert paper_file(again).read_bytes() == pdf
    paper_file(again).unlink()  # even a lost file comes back with the old wording
    assert len(paper_file(again).read_bytes()) == len(pdf)


def test_a_draft_that_no_longer_fits_is_not_approved(bank, make_draft, approve):
    paper = make_draft()
    assert not problem_with(paper)
    question = paper.items.get(question_order=3).question
    for change in ({"marks": 5}, {"status": "Inactive"}, {"unit_number": 3}, {"question_type": "Long"}):
        Question.objects.filter(pk=question.pk).update(**change)
        assert "Question 3" in problem_with(paper)
        with pytest.raises(PaperError, match="Question 3 was changed"):
            approve(paper)
        question.save()
    Question.objects.filter(pk=question.pk).update(difficulty="Hard")
    with pytest.raises(PaperError, match="difficulty"):
        approve(paper)
    paper.refresh_from_db()
    assert paper.status == "Draft" and not AuditLog.objects.exists()


def test_only_the_paper_that_was_read_can_be_approved(bank, make_draft, approve):
    paper = make_draft()
    seen = fingerprint(paper_content(paper))
    Question.objects.filter(pk=ids(paper)[0]).update(question_text="Another wording")
    with pytest.raises(PaperError, match="changed while this page was open"):
        approve(paper, seen=seen)
    approve(paper)


def test_a_pdf_that_fails_leaves_a_draft_and_no_file(bank, make_draft, approve, private_folder, monkeypatch):
    paper = make_draft()

    def fail(*args, **kwargs):
        raise RuntimeError("disk full")

    monkeypatch.setattr("papers.services.record_audit", fail)
    with pytest.raises(RuntimeError):
        approve(paper)
    paper.refresh_from_db()
    assert paper.status == "Draft" and not list(private_folder.rglob("*.pdf"))


# ---------- What the preview says ----------


def test_the_summary_counts_marks_and_finds_units_without_a_question(bank, make_draft):
    paper = make_draft(units=[1, 2, 7], difficulty={"Easy": 50, "Medium": 50, "Hard": 0})
    summary = summarise(paper)
    assert summary["empty_units"] == [7]
    assert sum(entry["marks"] for entry in summary["outcomes"]) == sum(entry["marks"] for entry in summary["levels"]) == 28
    assert {entry["name"]: entry["count"] for entry in summary["difficulty"]} == {"Easy": 3, "Medium": 3, "Hard": 0}
    Question.objects.update(course_outcome="", bloom_level=None)
    assert [entry["name"] for entry in summarise(paper)["outcomes"]] == ["Not set"]


def test_numbers_run_through_all_sections(bank, make_draft):
    content = paper_content(make_draft())
    assert [question["number"] for section in content["sections"] for question in section["questions"]] == [1, 2, 3, 4, 5, 6]
    assert [section["marks"] for section in content["sections"]] == [8, 20]
    assert content["duration"] == "1 hour 30 minutes" and content["exam_date"] == "18 January 2027"


# ---------- Questions ----------


def test_a_used_question_cannot_be_deleted(bank, make_draft):
    paper = make_draft()
    used = Question.objects.get(pk=ids(paper)[0])
    with pytest.raises(PaperError, match="used in a paper"):
        delete_question(used)
    free = next(question for question in bank if question.pk not in ids(paper))
    delete_question(free)
    assert Question.objects.count() == 17


# ---------- Deleting a draft ----------


def test_deleting_a_draft_frees_its_questions_and_is_recorded(bank, make_draft, admin):
    paper = make_draft()
    other = make_draft(total_marks=2, sections=[{"name": "A", "type": "Short", "count": 1, "marks_each": 2}],
                       difficulty={"Easy": 100, "Medium": 0, "Hard": 0})
    shared = paper.items.filter(question__difficulty="Easy", question__marks=2).first().question_id
    other.items.update(question=shared)
    only_here = set(ids(paper)) - {shared}
    delete_draft(paper, by=admin)
    assert list(QuestionPaper.objects.all()) == [other] and ids(other) == [shared]
    delete_question(Question.objects.get(pk=only_here.pop()))
    with pytest.raises(PaperError, match="used in a paper"):
        delete_question(Question.objects.get(pk=shared))
    row = AuditLog.objects.get()
    assert (row.action, row.user, row.new_value) == ("Question paper deleted", admin, None)
    assert row.old_value["exam"] == "First internal test" and row.old_value["marks"] == 28


def test_an_approved_paper_cannot_be_deleted(bank, make_draft, approve, admin):
    paper = make_draft()
    stale = QuestionPaper.objects.get(pk=paper.pk)  # loaded while it was still a draft
    approve(paper)
    for record in (paper, stale):
        with pytest.raises(PaperError, match="already approved"):
            delete_draft(record, by=admin)
    assert QuestionPaper.objects.count() == 1 and len(ids(paper)) == 6 and AuditLog.objects.count() == 1


def test_a_draft_that_is_gone_says_so(bank, make_draft, admin):
    paper = make_draft()
    stale = QuestionPaper.objects.get(pk=paper.pk)
    delete_draft(paper, by=admin)
    for change in (lambda: delete_draft(stale, by=admin), lambda: regenerate_paper(stale)):
        with pytest.raises(PaperError, match="deleted"):
            change()
