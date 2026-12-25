import datetime
import json
import re

import pytest
from django.urls import reverse

from academics.models import Subject
from papers.models import Question, QuestionPaper
from papers.services import paper_content, regenerate_paper

pytestmark = pytest.mark.django_db


@pytest.fixture
def office(client, admin):
    client.force_login(admin)
    return client


def text_of(response):
    """The words on the page, without tags and extra spaces."""
    body = re.sub(r"<(script|template)\b.*?</\1>", " ", response.content.decode(), flags=re.S)
    return " ".join(re.sub(r"<[^>]+>", " ", body).replace("&#x27;", "'").split())


# ---------- The question bank ----------


def question(subject, /, **changes):
    return {
        "subject": subject.pk, "unit_number": 2, "question_text": "What is a queue?", "question_type": "Short",
        "difficulty": "Easy", "marks": 2, "course_outcome": "CO2", "bloom_level": 1,
    } | changes


def test_add_edit_and_switch_off_a_question(office, subject):
    office.post(reverse("question_add"), question(subject, question_text="  What is\r\n a queue?  "))
    saved = Question.objects.get()
    assert (saved.question_text, saved.unit_number, saved.status) == ("What is\n a queue?", 2, "Active")
    edit = reverse("question_edit", args=[saved.pk])
    office.post(edit, question(subject, marks=5, course_outcome="", bloom_level=""))
    saved.refresh_from_db()
    assert (saved.marks, saved.course_outcome, saved.bloom_level) == (5, "", None)
    for status in ("Inactive", "Active"):
        assert office.post(reverse("question_status", args=[saved.pk]), {"status": status}).url == edit
        saved.refresh_from_db()
        assert saved.status == status
    assert office.post(reverse("question_status", args=[saved.pk]), {"status": "Gone"}).status_code == 400


def test_an_old_tab_does_not_undo_a_question_that_was_saved_meanwhile(office, subject, add_question):
    saved = add_question("What is a stack?")
    url = reverse("question_edit", args=[saved.pk])
    seen = lambda: re.search(r'name="seen" value="(\w+)"', office.get(url).content.decode())[1]
    first_tab = second_tab = seen()
    assert office.post(url, question(subject, question_text="What is a deque?", seen=first_tab)).status_code == 302
    response = office.post(url, question(subject, question_text="What is a stack?", marks=5, seen=second_tab))
    assert "This question was changed while this page was open." in text_of(response)
    saved.refresh_from_db()
    assert (saved.question_text, saved.marks) == ("What is a deque?", 2)
    assert office.post(url, question(subject, marks=5, seen=seen())).status_code == 302


@pytest.mark.parametrize(
    ("change", "message"),
    [
        ({"question_text": "  "}, "Enter the question"),
        ({"question_text": "what IS  a stack?"}, "already in the question bank"),
        ({"question_text": "Prove that 2 ∈ {1, 2} 语"}, "can't print"),
        ({"question_text": "What is a क्षेत्र?"}, "can't print क ् ष"),
        ({"unit_number": 0}, "1 or more"),
        ({"marks": 0}, "1 or more"),
        ({"question_type": "Essay"}, "Choose the"),
        ({"difficulty": ""}, "Choose the difficulty"),
        ({"subject": ""}, "Choose the subject"),
    ],
)
def test_a_question_that_makes_no_sense_is_refused(office, subject, add_question, change, message):
    add_question("What is a stack?")
    response = office.post(reverse("question_add"), question(subject, **change))
    assert response.status_code == 200 and message in text_of(response)
    assert Question.objects.count() == 1


def test_search_and_filters(office, bank, add_question):
    add_question("Define recursion.", unit_number=4, status="Inactive", course_outcome="", bloom_level=None)

    def found(**filters):
        return office.get(reverse("question_bank"), filters).context["paginator"].count

    assert found() == 19 and found(q="RECURSION") == 1 and found(q="nothing") == 0
    assert found(unit_number=1) == 6 and found(question_type="Long") == 6 and found(difficulty="Medium") == 9
    assert found(marks=10) == 6 and found(status="Inactive") == 1 and found(course_outcome="CO2") == 6
    assert found(bloom_level=3) == 6 and found(unit_number=1, question_type="Long", difficulty="Easy") == 1
    assert found(marks="nonsense") == 19


def test_the_list_needs_the_same_queries_for_more_rows(office, bank, django_assert_max_num_queries):
    with django_assert_max_num_queries(14):
        office.get(reverse("question_bank"))


def test_only_an_unused_question_can_be_deleted(office, bank, make_draft):
    paper = make_draft()
    used = paper.items.first().question
    free = Question.objects.exclude(paper_items__isnull=False).first()
    page = text_of(office.get(reverse("question_edit", args=[used.pk])))
    assert "Delete question" not in page and "can't be deleted" in page
    assert "can't be deleted" in text_of(office.post(reverse("question_delete", args=[used.pk]), follow=True))
    assert "Delete question" in text_of(office.get(reverse("question_edit", args=[free.pk])))
    assert "Question deleted." in text_of(office.post(reverse("question_delete", args=[free.pk]), follow=True))
    assert Question.objects.filter(pk=used.pk).exists() and not Question.objects.filter(pk=free.pk).exists()


def test_a_used_question_keeps_its_subject(office, bank, make_draft, subject):
    other = type(subject).objects.create(course=subject.course, semester=3, subject_code="X1", subject_name="X", credits=1)
    used = make_draft().items.first().question
    office.post(reverse("question_edit", args=[used.pk]), question(other))
    used.refresh_from_db()
    assert used.subject == subject and used.question_text == "What is a queue?"


# ---------- The coverage map ----------


def test_the_map_counts_what_is_in_the_bank(office, bank, add_question, subject):
    add_question("Off", status="Inactive", difficulty="Hard")
    add_question("On", unit_number=7, difficulty="Hard", marks=5)

    def rows(**filters):
        context = office.get(reverse("question_map"), {"subject": subject.pk} | filters).context
        return {row["unit"]: [cell["count"] for cell in row["cells"]] for row in context["rows"]}

    assert rows() == {1: [3, 3, 0], 2: [3, 3, 0], 3: [3, 3, 0], 4: [0] * 3, 5: [0] * 3, 6: [0] * 3, 7: [0, 0, 1]}
    assert rows(question_type="Long")[1] == [1, 1, 0] and rows(marks=2)[2] == [2, 2, 0]
    assert rows(marks=5)[7] == [0, 0, 1] and rows(marks=5)[1] == [0, 0, 0]


def test_a_cell_opens_the_add_page_with_its_unit_and_difficulty(office, bank, subject):
    page = office.get(reverse("question_map"), {"subject": subject.pk, "question_type": "Long"})
    assert "None" in text_of(page)
    links = re.findall(r'href="(/manage/questions/add/\?[^"]+)"', page.content.decode())
    link = next(link for link in links if "unit_number=4" in link and "difficulty=Hard" in link).replace("&amp;", "&")
    initial = office.get(link).context["form"].initial
    assert (initial["subject"], initial["unit_number"], initial["difficulty"], initial["question_type"]) == (
        str(subject.pk), "4", "Hard", "Long"
    )
    done = office.post(link, question(subject, unit_number=4, difficulty="Hard", question_type="Long"))
    assert done.url.startswith(reverse("question_map"))


def test_the_map_opens_without_a_choice_and_without_questions(office, subject):
    assert office.get(reverse("question_map")).status_code == 200
    assert office.get(reverse("question_map"), {"subject": "x"}).status_code == 200


# ---------- Making a paper ----------


def pattern(**changes):
    return {
        "exam_name": " First  internal test ", "exam_date": "2027-01-18", "duration": 90, "total_marks": 28,
        "units": [1, 2], "easy": 50, "medium": 50, "hard": 0, "skip_recent_papers": 2,
        "form-TOTAL_FORMS": 3, "form-INITIAL_FORMS": 0,
        "form-0-type": "Short", "form-0-count": 4, "form-0-marks_each": 2,
        "form-1-type": "Long", "form-1-count": 2, "form-1-marks_each": 10,
        "form-2-type": "Short", "form-2-count": "", "form-2-marks_each": "",
    } | changes


def test_subjects_with_questions_come_first(office, bank, subject):
    empty = Subject.objects.create(
        subject_code="AA100", subject_name="Before all others", course=subject.course, semester=1, credits=4
    )
    assert list(office.get(reverse("paper_new")).context["object_list"]) == [subject, empty]


def test_the_first_step_lists_active_subjects(office, bank, subject):
    page = office.get(reverse("paper_new"))
    assert subject.subject_name in text_of(page) and reverse("paper_set", args=[subject.pk]) in page.content.decode()
    assert not office.get(reverse("paper_new"), {"semester": 5}).context["object_list"]
    subject.status = "Inactive"
    subject.save()
    assert not office.get(reverse("paper_new")).context["object_list"]
    assert office.get(reverse("paper_set", args=[subject.pk])).status_code == 404


def test_generate_a_paper(office, bank, subject, admin):
    response = office.post(reverse("paper_set", args=[subject.pk]), pattern())
    paper = QuestionPaper.objects.get()
    assert response.url.startswith(reverse("paper_detail", args=[paper.pk]))
    assert (paper.exam_name, paper.duration, paper.created_by) == ("First internal test", 90, admin)
    assert paper.pattern_json == {
        "sections": [
            {"name": "A", "type": "Short", "count": 4, "marks_each": 2},
            {"name": "B", "type": "Long", "count": 2, "marks_each": 10},
        ],
        "units": [1, 2], "difficulty": {"Easy": 50, "Medium": 50, "Hard": 0}, "skip_recent_papers": 2,
    }
    page = text_of(office.get(response.url))
    assert "Section A" in page and "Maximum marks: 28" in page and "18 January 2027" in page


@pytest.mark.parametrize(
    ("change", "message"),
    [
        ({"exam_name": ""}, "Enter the exam name"),
        ({"duration": 0}, "1 or more"),
        ({"total_marks": 30}, "Sections add up to 28 marks, but the paper is set to 30."),
        ({"units": []}, "Choose at least one unit"),
        ({"units": [9]}, "Choose at least one unit"),
        ({"easy": 60}, "adds up to 110%"),
        ({"easy": -50, "medium": 150}, "0 or more"),
        ({"skip_recent_papers": 6}, "5 or less"),
        ({"skip_recent_papers": ""}, "Enter how many recent papers to skip. 0 skips nothing."),
        ({"form-0-count": 0}, "1 or more"),
        ({"form-0-count": ""}, "Enter the"),
        ({"form-1-marks_each": 5, "total_marks": 18}, "Need 2 Long questions of 5 marks, but only 0 are available."),
        ({"hard": 50, "medium": 0}, "cannot match this difficulty mix"),
        ({"form-0-count": 99, "form-1-count": 2}, "at most 50"),
        (dict.fromkeys(["form-0-count", "form-0-marks_each", "form-1-count", "form-1-marks_each"], ""), "at least one section"),
    ],
)
def test_a_pattern_that_makes_no_sense_is_explained(office, bank, subject, change, message):
    response = office.post(reverse("paper_set", args=[subject.pk]), pattern(**change))
    assert response.status_code == 200 and message in text_of(response)
    assert not QuestionPaper.objects.exists()


def test_the_form_gets_the_numbers_it_counts_with(office, bank, subject, make_draft, approve):
    approve(make_draft())
    page = office.get(reverse("paper_set", args=[subject.pk])).content.decode()
    stock = json.loads(re.search(r'<script id="stock" type="application/json">(.*?)</script>', page, re.S)[1])
    assert sum(group["count"] for group in stock) == 18
    assert sum(group["count"] for group in stock if group["recent"] == 1) == 6


def test_a_draft_can_get_another_pattern(office, bank, make_draft):
    paper = make_draft()
    url = reverse("paper_edit", args=[paper.pk])
    page = office.get(url)
    assert page.context["form"].initial["exam_name"] == "First internal test" and page.context["form"].initial["easy"] == 50
    assert [row.initial["count"] for row in page.context["rows"].initial_forms or page.context["rows"].forms if row.initial] == [4, 2]
    office.post(url, pattern(exam_name="Second internal test", units=[3, 2]))
    paper.refresh_from_db()
    assert paper.exam_name == "Second internal test" and paper.pattern_json["units"] == [2, 3]
    assert QuestionPaper.objects.count() == 1


# ---------- Preview, regenerate, approve ----------


def test_the_preview_warns_about_a_unit_without_a_question(office, bank, make_draft):
    page = text_of(office.get(reverse("paper_detail", args=[make_draft(units=[1, 2, 4]).pk])))
    assert "No question comes from unit 4" in page


def test_regenerate_and_approve(office, bank, make_draft):
    paper = make_draft(units=[1, 2, 3])
    detail = reverse("paper_detail", args=[paper.pk])
    assert office.get(reverse("paper_pdf", args=[paper.pk])).status_code == 404
    before = [item.question_id for item in paper.items.all()]
    for _ in range(8):  # one try could give the same questions by chance
        assert office.post(reverse("paper_regenerate", args=[paper.pk])).url.startswith(detail)
    assert [item.question_id for item in paper.items.all()] != before

    seen = office.get(detail).context["seen"]
    assert "Read it again" in text_of(office.post(reverse("paper_approve", args=[paper.pk]), {"seen": "old"}, follow=True))
    assert "Question paper approved" in text_of(office.post(reverse("paper_approve", args=[paper.pk]), {"seen": seen}, follow=True))
    pdf = office.get(reverse("paper_pdf", args=[paper.pk]))
    assert pdf["Content-Type"] == "application/pdf" and b"".join(pdf.streaming_content).startswith(b"%PDF")
    assert "CS301-first-internal-test.pdf" in pdf["Content-Disposition"]


def test_an_approved_paper_has_no_way_to_change(office, bank, make_draft, approve):
    paper = approve(make_draft())
    before = office.get(reverse("paper_detail", args=[paper.pk])).content
    page = before.decode()
    assert reverse("paper_regenerate", args=[paper.pk]) not in page and reverse("paper_edit", args=[paper.pk]) not in page
    for url, data in (
        (reverse("paper_regenerate", args=[paper.pk]), {}), (reverse("paper_approve", args=[paper.pk]), {"seen": "x"}),
        (reverse("paper_edit", args=[paper.pk]), pattern()),
    ):
        assert "already approved" in text_of(office.post(url, data, follow=True))
    assert office.get(reverse("paper_edit", args=[paper.pk])).status_code == 302
    for item in paper.items.all():  # through the edit page this time, the way it really happens
        office.post(reverse("question_edit", args=[item.question_id]), question(paper.subject, question_text=f"New {item.pk}"))
    after = office.get(reverse("paper_detail", args=[paper.pk])).content.decode()
    assert "New " not in text_of(office.get(reverse("paper_detail", args=[paper.pk])))
    sheet = re.compile(r"<article.*?</article>", re.S)
    assert sheet.search(after)[0] == sheet.search(page)[0]


def test_an_edit_reaches_a_draft(office, bank, make_draft):
    paper = make_draft()
    Question.objects.filter(pk=paper.items.first().question_id).update(question_text="Reworded question")
    assert "Reworded question" in text_of(office.get(reverse("paper_detail", args=[paper.pk])))


def test_typed_markup_is_shown_as_text(office, bank, make_draft):
    paper = make_draft()
    Question.objects.filter(pk=paper.items.first().question_id).update(question_text="<script>alert(1)</script>")
    assert b"<script>alert(1)" not in office.get(reverse("paper_detail", args=[paper.pk])).content


def test_past_papers(office, bank, make_draft, approve):
    approve(make_draft(exam_name="Final exam"))
    make_draft(exam_name="Class test")

    def names(**filters):
        return {paper.exam_name for paper in office.get(reverse("paper_list"), filters).context["page_obj"]}

    assert names() == {"Final exam", "Class test"} and names(status="Approved") == {"Final exam"}
    assert names(q="class") == {"Class test"} and names(q="CS301") == names() and names(semester=1) == set()


def test_no_paper_page_is_kept_by_the_browser(office, bank, make_draft):
    """Exam papers are secret, so Back after logging out must not show one."""
    page = office.get(reverse("paper_detail", args=[make_draft().pk]))
    assert "no-store" in page["Cache-Control"]


def test_dates_and_content_agree(bank, make_draft):
    paper = make_draft()
    paper.refresh_from_db()
    assert paper.exam_date == datetime.date(2027, 1, 18)
    assert paper_content(regenerate_paper(paper))["total_marks"] == 28


def test_a_difficulty_without_questions_reads_none(office, bank, make_draft):
    page = office.get(reverse("paper_detail", args=[make_draft().pk])).content.decode()
    assert re.search(r"<dt>Hard</dt>\s*<dd class=\"none\">None</dd>", page)
    assert 'width="%"' not in page and 'width="0%"' in page


# ---------- Deleting a draft ----------


def test_a_draft_can_be_deleted_after_a_question(office, bank, make_draft):
    paper = make_draft()
    detail, delete = reverse("paper_detail", args=[paper.pk]), reverse("paper_delete", args=[paper.pk])
    page = office.get(detail)
    assert "Delete this draft?" in text_of(page) and delete in page.content.decode()
    assert office.get(delete).status_code == 405 and QuestionPaper.objects.exists()
    response = office.post(delete, follow=True)
    assert response.redirect_chain[-1][0] == reverse("paper_list") and "Draft deleted." in text_of(response)
    assert not QuestionPaper.objects.exists() and office.post(delete).status_code == 404


def test_an_approved_paper_is_never_deleted(office, bank, make_draft, approve):
    paper = approve(make_draft())
    delete = reverse("paper_delete", args=[paper.pk])
    assert delete not in office.get(reverse("paper_detail", args=[paper.pk])).content.decode()
    assert "already approved" in text_of(office.post(delete, follow=True))
    assert QuestionPaper.objects.get().items.count() == 6


def test_the_map_opens_in_a_new_college_without_subjects(client, admin):
    client.force_login(admin)
    assert client.get(reverse("question_map")).status_code == 200
