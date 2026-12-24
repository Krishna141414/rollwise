"""The printed report: A4 on its side, with the headings and the page number on every page."""
import datetime
import io

from django.conf import settings
from django.utils.html import escape
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.pdfbase.pdfmetrics import stringWidth
from reportlab.pdfgen.canvas import Canvas
from reportlab.platypus import LongTable, Paragraph, SimpleDocTemplate, Spacer, Table

from . import pdf
from .reports import Report, as_text, day_text

PAGE = landscape(A4)
MARGIN, BOTTOM = 12 * mm, 16 * mm
WIDTH = PAGE[0] - 2 * MARGIN
SIDE, ABOVE = 1.6 * mm, 1.3 * mm  # the space inside a cell
SIZE = 8.5

TITLE = ParagraphStyle("report title", pdf.STRONG, fontSize=15, leading=20)
COLLEGE = ParagraphStyle("report college", pdf.STRONG, fontSize=10, textColor=pdf.BRAND)
CELL = ParagraphStyle("cell", pdf.BODY, fontSize=SIZE, leading=11.5, splitLongWords=True)
HEAD = ParagraphStyle("head", CELL, fontName=pdf.BOLD, fontSize=8, textColor=pdf.MUTED)
STRONG = ParagraphStyle("strong cell", CELL, fontName=pdf.BOLD)
RIGHT = {
    style.name: ParagraphStyle(f"{style.name} right", style, alignment=pdf.TA_RIGHT) for style in (CELL, HEAD, STRONG)
}


class NumberedCanvas(Canvas):
    """Keeps the pages until the last one is known, and only then writes "Page 1 of 3" on each."""

    footer = ""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.finished = []

    def showPage(self):
        self.finished.append(dict(self.__dict__))
        self._startPage()

    def save(self):
        for page in self.finished:
            self.__dict__.update(page)
            self.setFont(pdf.REGULAR, 8)
            self.setFillColor(pdf.MUTED)
            self.drawString(MARGIN, 8 * mm, self.footer)
            self.drawRightString(PAGE[0] - MARGIN, 8 * mm, f"Page {self._pageNumber} of {len(self.finished)}")
            super().showPage()
        super().save()


def build_report_pdf(report: Report, filters: str, made_on: datetime.date) -> bytes:
    pdf.register_fonts()
    made = f"Made on {day_text(made_on)}"
    story = [
        Paragraph(escape(settings.BRAND_NAME), COLLEGE), Paragraph(escape(report.title), TITLE),
        Paragraph(pdf.with_maths(f"{escape(filters)}. {made}."), pdf.LABEL), Paragraph(escape(report.note), pdf.LABEL),
        Spacer(0, 3 * mm), figure_table(report), Spacer(0, 4 * mm), report_table(report),
    ]
    file = io.BytesIO()
    document = SimpleDocTemplate(
        file, pagesize=PAGE, leftMargin=MARGIN - 6, rightMargin=MARGIN - 6, topMargin=MARGIN - 6, bottomMargin=BOTTOM - 6,
        title=report.title, author=settings.BRAND_NAME,
    )  # 6 is the frame's own padding
    canvas = type("ReportCanvas", (NumberedCanvas,), {"footer": f"{settings.BRAND_NAME}, {report.title.lower()}. {made}."})
    document.build(story, canvasmaker=canvas)
    return file.getvalue()


def figure_table(report: Report) -> Table:
    values = [Paragraph(escape(figure.text), STRONG) for figure in report.figures]
    labels = [Paragraph(escape(figure.label), pdf.LABEL) for figure in report.figures]
    return Table([values, labels], WIDTH / 6, hAlign="LEFT", style=[
        ("LEFTPADDING", (0, 0), (-1, -1), 0), ("TOPPADDING", (0, 0), (-1, -1), 0), ("BOTTOMPADDING", (0, 0), (-1, -1), 1),
    ])


def report_table(report: Report) -> LongTable:
    share = WIDTH / sum(column.width for column in report.columns)
    widths = [column.width * share for column in report.columns]
    lines = [
        [cell(column.title, column, width, HEAD) for column, width in zip(report.columns, widths)],
        *([cell(as_text(value, column.kind), column, width, CELL) for value, column, width in zip(row, report.columns, widths)]
          for row in report.rows),
    ]
    if report.totals:
        lines.append([
            cell(as_text(value, column.kind) if value is not None else "", column, width, STRONG)
            for value, column, width in zip(report.totals, report.columns, widths)
        ])
    style = [
        ("FONT", (0, 0), (-1, -1), pdf.REGULAR, SIZE, CELL.leading), ("TEXTCOLOR", (0, 0), (-1, -1), pdf.TEXT),
        ("VALIGN", (0, 0), (-1, -1), "TOP"), ("BACKGROUND", (0, 0), (-1, 0), pdf.SUNKEN),
        ("LEFTPADDING", (0, 0), (-1, -1), SIDE), ("RIGHTPADDING", (0, 0), (-1, -1), SIDE),
        ("TOPPADDING", (0, 0), (-1, -1), ABOVE), ("BOTTOMPADDING", (0, 0), (-1, -1), ABOVE),
        ("LINEBELOW", (0, 0), (-1, -1), 0.4, pdf.LINE),
        *(("ALIGN", (place, 0), (place, -1), "RIGHT") for place, column in enumerate(report.columns) if column.is_number),
    ]
    if report.totals:
        style.append(("LINEABOVE", (0, -1), (-1, -1), 0.9, pdf.TEXT))
    # With the heights known, a table over hundreds of pages isn't measured again on each of them.
    heights = [2 * ABOVE + max(height_of(part, width) for part, width in zip(line, widths)) for line in lines]
    return LongTable(lines, widths, heights, repeatRows=1, style=style)


def cell(text: str, column, width: float, style: ParagraphStyle):
    """Plain text where it fits on one line, because thousands of Paragraphs are slow. Anything longer wraps."""
    fits = style is CELL and stringWidth(text, pdf.REGULAR, SIZE) <= width - 2 * SIDE
    if fits and all(letter.isascii() or pdf.has_letter(pdf.REGULAR, letter) for letter in text):
        return text
    return Paragraph(pdf.with_maths(escape(text)), RIGHT[style.name] if column.is_number else style)


def height_of(part, width: float) -> float:
    return CELL.leading if isinstance(part, str) else part.wrap(width - 2 * SIDE, PAGE[1])[1]
