import re

import pytest

from core import pdf
from fees.models import FeePayment
from fees.receipt import build_receipt, receipt_rows


def pages(content: bytes) -> int:
    return len(re.findall(rb"/Type /Page\b", content))


def test_the_receipt_shows_the_payment_and_the_balance_of_that_day(fee, pay, set_plan):
    set_plan(fee, ("10000", 12, 1), ("15000", 12, 20), concession="5000")
    first = pay(fee, "4000")
    second = pay(fee, "11000", mode="UPI", reference="UTR778")
    pay(fee, "10000")
    set_plan(fee, concession="5000")  # later changes must not show up

    rows = dict(receipt_rows(FeePayment.objects.get(pk=second.pk)))
    assert rows["Total fee"] == "₹30,000.00" and rows["Concession"] == "₹5,000.00"
    assert rows["Net fee"] == "₹25,000.00" and rows["Paid so far"] == "₹15,000.00"
    assert rows["Still pending"] == "₹10,000.00"
    assert dict(receipt_rows(FeePayment.objects.get(pk=first.pk)))["Still pending"] == "₹21,000.00"


def test_a_long_name_and_typed_markup_still_give_one_page(fee, pay, student):
    student.user.name = "Venkata Satyanarayana Lakshmi Narasimha Subrahmanya Raghavendra " * 2 + "<b>&"
    student.user.save()
    payment = pay(fee, "100", mode="Bank", reference="X" * 100)
    content = build_receipt(FeePayment.objects.get(pk=payment.pk))
    assert content.startswith(b"%PDF") and pages(content) == 1


@pytest.mark.parametrize("name", [pdf.REGULAR, pdf.BOLD])
def test_the_fonts_have_the_rupee_sign(name):
    pdf.register_fonts()
    from reportlab.pdfbase import pdfmetrics

    assert ord("₹") in pdfmetrics.getFont(name).face.charToGlyph


def test_the_brand_comes_from_the_settings(fee, pay, settings):
    settings.BRAND_NAME = "Another College"
    payment = pay(fee, "100")
    assert b"Another College" in build_receipt(FeePayment.objects.get(pk=payment.pk))  # the PDF's author field
