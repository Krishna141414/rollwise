import datetime
from decimal import Decimal

import pytest
from django.utils import timezone

from fees.models import FeeStructure
from fees.services import assign_fee, record_payment, set_terms
from students.services import create_student

DUE = datetime.date(2026, 12, 20)


@pytest.fixture
def structure(course):
    return FeeStructure.objects.create(
        course=course, academic_year="2026-27", semester=3, fee_type="Tuition fee", amount=Decimal("30000.00")
    )


@pytest.fixture
def fee(structure, student, admin):
    """₹30,000 in one part, due on 20 December 2026."""
    return assign_fee(structure, [student], due_date=DUE, by=admin)[0]


@pytest.fixture
def pay(admin):
    def pay(fee, amount, **details):
        details = {"mode": "Cash", "payment_date": timezone.localdate(), "by": admin} | details
        return record_payment(fee, amount=Decimal(amount), **details)

    return pay


@pytest.fixture
def set_plan(admin):
    """Instalments are written as (amount, month, day) in 2026, or as (amount, date)."""

    def set_plan(fee, *installments, concession="0", due_date=DUE, reason="Agreed with the office"):
        parts = [
            (Decimal(amount), day[0] if len(day) == 1 else datetime.date(2026, *day)) for amount, *day in installments
        ]
        return set_terms(
            fee, concession=Decimal(concession), due_date=due_date, installments=parts, reason=reason, by=admin
        )

    return set_plan


@pytest.fixture
def add_student(course):
    def add_student(roll_number, **changes):
        details = {
            "name": f"Student {roll_number}", "email": f"{roll_number}@example.com", "course": course, "semester": 3,
            "section": "A", "academic_year": "2026-27", "admission_year": 2025,
        }
        return create_student(roll_number=roll_number, **details | changes)[0]

    return add_student
