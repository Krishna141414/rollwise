import re

import pytest
from reportlab.platypus import Paragraph

from core import pdf
from papers import paper_pdf
from papers.models import Question
from papers.services import paper_content

pytestmark = pytest.mark.django_db


def pages(content):
    return len(re.findall(rb"/Type /Page\b", paper_pdf.build_paper(content)))


def words_of_pages(content, monkeypatch):
    """The words of each page, in the order they are printed."""
    printed = {}
    draw = Paragraph.draw

    def note(paragraph):
        printed.setdefault(paragraph.canv.getPageNumber(), []).append(paragraph.getPlainText())
        draw(paragraph)

    monkeypatch.setattr(Paragraph, "draw", note)
    paper_pdf.build(content, 1)
    return printed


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


def test_column_names_come_back_only_above_questions_that_go_on(bank, make_draft, monkeypatch):
    paper = make_draft()
    content = paper_content(paper)
    first, second = content["sections"][:2]
    for question in first["questions"]:
        question["text"] = "Line\n" * 14 + "end"  # more than one page of them
    printed = words_of_pages(content | {"sections": [first]}, monkeypatch)
    assert printed[1].count("Marks") == printed[2].count("Marks") == 1

    # Some length fills the first page, so that the second section starts at the top of the next one.
    first["questions"] = first["questions"][:1]
    for lines in range(24, 34):
        first["questions"][0]["text"] = "Line\n" * lines + "end"
        printed = words_of_pages(content, monkeypatch)
        if printed.get(2, [""])[0] == f"Section {second['name']}":
            assert printed[2].count("Marks") == 1
            return
    raise AssertionError("no length put the second section at the top of a page")


def test_a_page_with_only_the_last_note_has_no_column_names(bank, make_draft, monkeypatch):
    content = paper_content(make_draft())
    content["sections"] = content["sections"][:1]
    question = content["sections"][0]["questions"][0]
    content["sections"][0]["questions"] = [question]
    for lines in range(30, 45):
        question["text"] = "Line\n" * lines + "end"
        printed = words_of_pages(content, monkeypatch)
        if len(printed) == 2 and not any("Line" in words for words in printed[2]):
            assert "Marks" not in printed[2]
            return
    raise AssertionError("no length put the note alone on a page")


def test_a_section_heading_stays_with_its_first_question(bank, make_draft, monkeypatch):
    content = paper_content(make_draft())
    first, second = content["sections"][:2]
    first["questions"] = first["questions"][:1]
    second["questions"][0]["text"] = "Long\n" * 20 + "end"  # more than a third of a page
    for lines in range(1, 31, 3):
        first["questions"][0]["text"] = "Line\n" * lines + "end"
        for words in words_of_pages(content, monkeypatch).values():
            assert (f"Section {second['name']}" in words) == any("Long" in text and "end" in text for text in words)


# ---------- Maths signs ----------


def fonts_of(words):
    """Which font draws each character of the printed question."""
    pdf.register_fonts()
    return {letter: part.fontName for part in paper_pdf.text(words).frags for letter in part.text if not letter.isspace()}


def test_maths_signs_come_from_the_maths_font_and_nothing_else_does():
    fonts = fonts_of("R ⋈ S if x ≤ 5 × 2, y ≥ √n, ₹10 ≠ z and a ∈ A < B & ∑")
    assert {letter for letter, font in fonts.items() if font == pdf.MATHS} == set("⋈≤≥√≠∈∑")
    assert {fonts[letter] for letter in "RSx×₹<&,"} == {pdf.REGULAR}


def test_only_a_sign_that_no_font_has_is_unprintable():
    assert pdf.unprintable("a ≤ b ≥ c ≠ d ∈ E √f ⋈ g ∪ h ⊆ i ∀ ∃ → × ₹") == []
    assert pdf.unprintable("x ≤ 语 and த 语 😀") == ["语", "த", "😀"]


def test_hindi_is_unprintable_although_the_font_has_its_letters():
    """ReportLab sets one letter after the other, but Hindi letters join and change places."""
    assert pdf.unprintable("हिन्दी ₹5 ≤ १") == ["ह", "ि", "न", "्", "द", "ी", "१"]


def test_a_paper_with_maths_in_every_place_is_built(bank, make_draft):
    paper = make_draft(exam_name="Test on R ⋈ S")
    Question.objects.filter(pk=paper.items.first().question_id).update(
        question_text="Show that √n ≤ n\n    for all n ∈ {1, 2} and 𝑥 ≠ 0"
    )
    printed = paper_pdf.build_paper(paper_content(paper))
    assert b"NotoSansMath" in printed and pages(paper_content(paper)) == 1
