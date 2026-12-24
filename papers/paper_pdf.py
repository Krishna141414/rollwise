"""The printed question paper: A4, marks on the right, and a question never splits from its number."""
import io
import re

from django.utils.html import escape
from reportlab.lib.enums import TA_CENTER
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.platypus import CondPageBreak, HRFlowable, Paragraph, SimpleDocTemplate, Spacer, Table

from core import pdf

from .models import Question

MARGIN, TOP, BOTTOM = 18 * mm, 18 * mm, 20 * mm
WIDTH = A4[0] - 2 * MARGIN
HEIGHT = A4[1] - TOP - BOTTOM
NUMBER, OUTCOME, LEVEL, MARKS = 9 * mm, 12 * mm, 11 * mm, 15 * mm

BODY = ParagraphStyle("paper", pdf.BODY, fontSize=10.5, leading=15.5)
CENTRE = ParagraphStyle("paper centre", BODY, alignment=TA_CENTER)
RIGHT = ParagraphStyle("paper right", BODY, alignment=pdf.TA_RIGHT)
STRONG = ParagraphStyle("paper strong", BODY, fontName=pdf.BOLD)
COLLEGE = ParagraphStyle("college", CENTRE, fontName=pdf.BOLD, fontSize=16, leading=22)
EXAM = ParagraphStyle("exam", CENTRE, fontName=pdf.BOLD, fontSize=12, leading=18)
SECTION = ParagraphStyle("section", STRONG, fontSize=11.5, leading=16)
LABEL_CENTRE = ParagraphStyle("label centre", pdf.LABEL, alignment=TA_CENTER)
LABEL_RIGHT = ParagraphStyle("paper label right", pdf.LABEL, alignment=pdf.TA_RIGHT)

KINDS = {"Short": "Short answer questions", "Long": "Long answer questions"}


def columns(content: dict) -> list[str]:
    return ["", "", *(["CO", "BL"] if content["has_tags"] else []), "Marks"]


def widths(content: dict) -> list[float]:
    fixed = [NUMBER, *([OUTCOME, LEVEL] if content["has_tags"] else []), MARKS]
    return [NUMBER, WIDTH - sum(fixed), *fixed[1:]]


class QuestionRow(Table):
    pass


class PaperTemplate(SimpleDocTemplate):
    """Prints the column names again on a page that goes on with questions, but not above a new section."""

    labels: Table
    first = None

    def beforePage(self):
        self.first = None

    def afterFlowable(self, flowable):
        if self.first is None and isinstance(flowable, Table):  # page breaks come through here too
            self.first = flowable

    def afterPage(self):
        if isinstance(self.first, QuestionRow):
            self.labels.wrapOn(self.canv, WIDTH, HEIGHT)
            self.labels.drawOn(self.canv, MARGIN, A4[1] - TOP + 1 * mm)


def build_paper(content: dict) -> bytes:
    pdf.register_fonts()
    total = build(content, None)[1]  # once to count the pages, and once more to print "of 3"
    return build(content, total)[0]


def build(content: dict, total: int | None) -> tuple[bytes, int]:
    title = f"{content['subject_code']} {content['subject_name']}"

    def footer(canvas, document):
        canvas.saveState()
        canvas.setFont(pdf.REGULAR, 8.5)
        canvas.setFillColor(pdf.MUTED)
        canvas.drawString(MARGIN, 11 * mm, content["subject_code"])
        canvas.drawRightString(A4[0] - MARGIN, 11 * mm, f"Page {document.page} of {total}")
        canvas.restoreState()

    file = io.BytesIO()
    document = PaperTemplate(
        file, pagesize=A4, leftMargin=MARGIN - 6, rightMargin=MARGIN - 6, topMargin=TOP - 6, bottomMargin=BOTTOM - 6,
        title=f"{content['exam_name']}, {title}", author=content["college"],
    )  # 6 is the frame's own padding
    document.labels = Table([label_row(content)], widths(content), style=PLAIN)
    document.build(story_of(content, title), onFirstPage=footer, onLaterPages=footer)
    return file.getvalue(), document.page


PLAIN = [
    ("VALIGN", (0, 0), (-1, -1), "TOP"), ("LEFTPADDING", (0, 0), (-1, -1), 0), ("RIGHTPADDING", (0, 0), (-1, -1), 0),
    ("TOPPADDING", (0, 0), (-1, -1), 0), ("BOTTOMPADDING", (0, 0), (-1, -1), 0),
]


def story_of(content: dict, title: str) -> list:
    rule = {"width": "100%", "thickness": 1, "color": pdf.TEXT}
    story = [
        text(content["college"], COLLEGE), text(content["exam_name"], EXAM),
        text(f"{content['course']}, semester {content['semester']}", CENTRE),
        HRFlowable(**rule, spaceBefore=3 * mm, spaceAfter=2.5 * mm),
        Table([
            [text(title, STRONG), text(f"Date: {content['exam_date']}", RIGHT)],
            [text(f"Time: {content['duration']}"), text(f"Maximum marks: {content['total_marks']}", RIGHT)],
        ], [WIDTH * 0.62, WIDTH * 0.38], style=[*PLAIN, ("BOTTOMPADDING", (0, 0), (-1, 0), 1 * mm)]),
        HRFlowable(**rule, spaceBefore=2.5 * mm, spaceAfter=3 * mm),
        text("Answer all questions.", CENTRE),
    ]
    for section in content["sections"]:
        rows = [question_row(question, content) for question in section["questions"]]
        heading = section_heading(section, content)
        # A heading alone at the foot of a page would leave its first question on the next one.
        first = HEIGHT / 3 if rows[0].splitInRow else rows[0].wrap(WIDTH, HEIGHT)[1]
        needed = heading.wrap(WIDTH, HEIGHT)[1] + first + 5 * mm
        story += [CondPageBreak(min(needed, HEIGHT)), Spacer(0, 5 * mm), heading, *rows]
    if content["has_tags"]:
        story += [Spacer(0, 6 * mm), text(legend(content), pdf.LABEL)]
    return story


def section_heading(section: dict, content: dict) -> Table:
    sums = f"{section['count']} × {section['marks_each']} = {section['marks']} marks"
    heading = [text(f"Section {section['name']}", SECTION), text(f"{KINDS[section['type']]}, {sums}", pdf.LABEL)]
    row = label_row(content)
    row[0] = heading
    return Table([row], widths(content), style=[
        *PLAIN, ("SPAN", (0, 0), (1, 0)), ("VALIGN", (2, 0), (-1, 0), "BOTTOM"),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 1.5 * mm), ("LINEBELOW", (0, 0), (-1, 0), 0.5, pdf.MUTED),
    ])


def label_row(content: dict) -> list:
    names = columns(content)
    return [*("" for _ in names[:2]), *(text(name, LABEL_CENTRE) for name in names[2:-1]), text(names[-1], LABEL_RIGHT)]


def question_row(question: dict, content: dict) -> QuestionRow:
    tags = [text(question["outcome"], CENTRE), text(f"L{question['level']}", CENTRE)] if content["has_tags"] else []
    words = text(question["text"])
    # Only a question that is longer than a whole page may split.
    too_long = words.wrap(widths(content)[1], HEIGHT)[1] > HEIGHT - 12 * mm
    return QuestionRow(
        [[text(f"{question['number']}."), words, *tags, text(str(question["marks"]), RIGHT)]], widths(content),
        style=[*PLAIN, ("TOPPADDING", (0, 0), (-1, -1), 2.2 * mm), ("BOTTOMPADDING", (0, 0), (-1, -1), 1.2 * mm),
               ("RIGHTPADDING", (1, 0), (1, 0), 4 * mm)],
        splitInRow=int(too_long),
    )


def legend(content: dict) -> str:
    levels = sorted({question["level"] for section in content["sections"] for question in section["questions"]})
    names = ", ".join(f"L{level} {Question.BloomLevel(level).label}" for level in levels)
    return f"CO: course outcome. BL: Bloom's level ({names})."


def text(words: str, style: ParagraphStyle = BODY) -> Paragraph:
    """A Paragraph reads tags and drops spaces, but people type both, for example in a piece of code."""
    lines = (re.sub(r"^ +", lambda spaces: "&nbsp;" * len(spaces[0]), escape(line)) for line in words.splitlines())
    return Paragraph(pdf.with_maths("<br/>".join(lines)), style)
