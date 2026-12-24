import re

import pytest

from papers import paper_pdf
from papers.models import Question
from papers.services import paper_content

pytestmark = pytest.mark.django_db


def pages(content):
    return len(re.findall(rb"/Type /Page\b", paper_pdf.build_paper(content)))


def test_co_and_bl_columns_need_both_tags_on_every_question(bank, make_draft):
    paper = make_draft()
    assert paper_content(paper)["has_tags"]
    assert paper_pdf.columns(paper_content(paper)) == ["", "", "CO", "BL", "Marks"]
    one = paper.items.first().question
    for change in ({"course_outcome": ""}, {"bloom_level": None}):
        Question.objects.filter(pk=one.pk).update(**change)
        assert not paper_content(paper)["has_tags"]
        assert paper_pdf.columns(paper_content(paper)) == ["", "", "Marks"]
        one.save()


def test_typed_markup_and_new_lines_are_text(bank, make_draft):
    paper = make_draft()
    Question.objects.filter(pk=paper.items.first().question_id).update(
        question_text="Is <b>a</b> < b && c > d?\n(a) yes </para>\n(b) no"
    )
    assert pages(paper_content(paper)) == 1


def test_a_question_longer_than_a_page_still_prints(bank, make_draft):
    paper = make_draft()
    Question.objects.filter(pk=paper.items.first().question_id).update(question_text="Explain this long case. " * 450)
    assert pages(paper_content(paper)) >= 3


def test_a_question_moves_to_the_next_page_in_one_piece(bank, make_draft):
    paper = make_draft()
    Question.objects.filter(pk__in=paper.items.values("question")).update(question_text="Line\n" * 14 + "end")
    content = paper_content(paper)
    assert pages(content) == 3  # six blocks of 15 lines, two or three to a page
    row = paper_pdf.question_row(content["sections"][0]["questions"][0], content)
    height = row.wrap(paper_pdf.WIDTH, paper_pdf.HEIGHT)[1]
    assert row.split(paper_pdf.WIDTH, height - 20) == []  # nothing to print here, so all of it moves on
