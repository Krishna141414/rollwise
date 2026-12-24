"""The PDF receipt for one payment. It is made when somebody asks for it and never saved."""
import io

from django.conf import settings
from django.utils.html import escape
from reportlab.lib.pagesizes import A5
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.platypus import KeepInFrame, Paragraph, SimpleDocTemplate, Spacer, Table

from core import pdf
from core.money import ZERO, rupees

from .models import FeePayment

MARGIN = 14 * mm
WIDTH = A5[0] - 2 * MARGIN  # A5 has the shape of A4, so it fills an A4 sheet when printed

BRAND_NAME = ParagraphStyle("brand", pdf.STRONG, fontSize=15, leading=19)
TITLE = ParagraphStyle("title", pdf.STRONG_RIGHT, fontSize=11, leading=19, textColor=pdf.BRAND)
AMOUNT = ParagraphStyle("amount", pdf.STRONG, fontSize=22, leading=28, textColor=pdf.BRAND)
LABEL_RIGHT = ParagraphStyle("label right", pdf.LABEL, alignment=pdf.TA_RIGHT)


def receipt_rows(payment: FeePayment) -> list[tuple[str, str]]:
    """The balance just after this payment. Worked back from what was saved with it, so a concession that
    changed later doesn't rewrite an old receipt."""
    fee = payment.student_fee
    paid = sum((other.amount_paid for other in fee.payments.filter(pk__lte=payment.pk)), ZERO)
    net = paid + payment.pending_after
    return [
        ("Total fee", rupees(fee.total_amount)),
        ("Concession", rupees(fee.total_amount - net)),
        ("Net fee", rupees(net)),
        ("Paid so far", rupees(paid)),
        ("Still pending", rupees(payment.pending_after)),
    ]


def build_receipt(payment: FeePayment) -> bytes:
    pdf.register_fonts()
    fee, structure = payment.student_fee, payment.student_fee.fee_structure
    student = fee.student
    how = payment.payment_mode
    if payment.transaction_reference:
        how += f", reference {payment.transaction_reference}"
    for_what = [f"{structure.fee_type}, semester {structure.semester}, {structure.academic_year}"]
    if payment.installment_note:
        for_what.append(payment.installment_note)

    story = [
        two_columns([[Mark(), text(settings.BRAND_NAME, BRAND_NAME), text("Fee receipt", TITLE)]], [11 * mm, None, 32 * mm],
                    [("TOPPADDING", (2, 0), (2, 0), 4)]),  # puts the smaller title on the same line as the name
        Spacer(0, 5 * mm),
        two_columns([[
            [text("Receipt number", pdf.LABEL), text(payment.receipt_number, pdf.STRONG)],
            [text("Date", LABEL_RIGHT), text(f"{payment.payment_date:%d %b %Y}".lstrip("0"), pdf.STRONG_RIGHT)],
        ]], [None, WIDTH / 2], [("LINEABOVE", (0, 0), (-1, 0), 0.75, pdf.LINE), ("TOPPADDING", (0, 0), (-1, -1), 4 * mm)]),
        Spacer(0, 5 * mm),
        two_columns(
            [[[text("Amount received", pdf.LABEL), text(rupees(payment.amount_paid), AMOUNT), text(how, pdf.BODY)]]],
            [WIDTH],
            [("BACKGROUND", (0, 0), (-1, -1), pdf.SUNKEN), ("ROUNDEDCORNERS", [6] * 4),
             ("LEFTPADDING", (0, 0), (-1, -1), 5 * mm), ("RIGHTPADDING", (0, 0), (-1, -1), 5 * mm),
             ("TOPPADDING", (0, 0), (-1, -1), 4 * mm), ("BOTTOMPADDING", (0, 0), (-1, -1), 4.5 * mm)],
        ),
        Spacer(0, 6 * mm),
        two_columns([
            [text("Received from", pdf.LABEL), text(student.user.name, pdf.STRONG)],
            [text("Roll number", pdf.LABEL), text(student.roll_number)],
            [text("Course", pdf.LABEL), text(structure.course.course_name)],
            [text("For", pdf.LABEL), [text(line) for line in for_what]],
        ], [32 * mm, None], [("TOPPADDING", (0, 0), (-1, -1), 1 * mm), ("BOTTOMPADDING", (0, 0), (-1, -1), 1 * mm),
                                  ("TOPPADDING", (0, 0), (0, -1), 1 * mm + 1.6)]),
        Spacer(0, 5 * mm),
        balance_table(receipt_rows(payment)),
        Spacer(0, 16 * mm),
        two_columns(
            [[text(f"Recorded by {payment.recorded_by.name or payment.recorded_by.username}", pdf.LABEL),
              text("Signature and stamp", LABEL_RIGHT)]],
            [None, 45 * mm], [("LINEABOVE", (1, 0), (1, 0), 0.75, pdf.TEXT), ("TOPPADDING", (0, 0), (-1, -1), 1.5 * mm)],
        ),
    ]
    file = io.BytesIO()
    document = SimpleDocTemplate(
        file, pagesize=A5, leftMargin=MARGIN, rightMargin=MARGIN, topMargin=MARGIN, bottomMargin=MARGIN,
        title=f"Receipt {payment.receipt_number}", author=settings.BRAND_NAME,
    )
    # Shrinks only when a very long name or reference would need a second page. 12 is the frame's own padding.
    document.build([KeepInFrame(WIDTH - 12, document.height - 12, story, mode="shrink")])
    return file.getvalue()


class Mark(Spacer):
    def __init__(self):
        super().__init__(7 * mm, 7 * mm)

    def draw(self):
        pdf.draw_mark(self.canv, 0, 0, self.height)


def text(words: str, style: ParagraphStyle = pdf.BODY) -> Paragraph:
    return Paragraph(escape(words), style)  # a Paragraph reads tags, and people type names and references


def two_columns(rows: list, widths: list, extra: list = ()) -> Table:
    """A table without lines or padding. One width may be None, which takes the space that is left."""
    left = WIDTH - sum(width for width in widths if width)
    return Table(rows, [width or left for width in widths], style=[
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("LEFTPADDING", (0, 0), (-1, -1), 0), ("RIGHTPADDING", (0, 0), (-1, -1), 0),
        ("TOPPADDING", (0, 0), (-1, -1), 0), ("BOTTOMPADDING", (0, 0), (-1, -1), 0),
        *extra,
    ])


def balance_table(rows: list[tuple[str, str]]) -> Table:
    last = len(rows) - 1
    return two_columns(
        [
            [text(label, pdf.STRONG if number == last else pdf.BODY),
             text(amount, pdf.STRONG_RIGHT if number == last else pdf.BODY_RIGHT)]
            for number, (label, amount) in enumerate(rows)
        ],
        [None, WIDTH / 2],
        [("LINEABOVE", (0, 0), (-1, -1), 0.5, pdf.LINE), ("LINEABOVE", (0, last), (-1, last), 1, pdf.TEXT),
         ("LINEBELOW", (0, last), (-1, last), 0.5, pdf.LINE),
         ("TOPPADDING", (0, 0), (-1, -1), 1.6 * mm), ("BOTTOMPADDING", (0, 0), (-1, -1), 1.6 * mm)],
    )
