from decimal import Decimal

import pytest

from core.money import plain_rupees, rupees


@pytest.mark.parametrize(
    ("amount", "text"),
    [
        ("0", "₹0.00"),
        ("0.01", "₹0.01"),
        ("999.5", "₹999.50"),
        ("1000", "₹1,000.00"),
        ("99999.99", "₹99,999.99"),
        ("125000", "₹1,25,000.00"),
        ("12345678.90", "₹1,23,45,678.90"),
        ("99999999.99", "₹9,99,99,999.99"),
    ],
)
def test_rupees_are_grouped_the_indian_way(amount, text):
    assert rupees(Decimal(amount)) == text


def test_a_float_is_refused():
    with pytest.raises(TypeError):
        rupees(0.1)


@pytest.mark.parametrize(("amount", "text"), [
    ("125000", "₹1,25,000"), ("125000.00", "₹1,25,000"), ("1190500.50", "₹11,90,500.50"), ("0.05", "₹0.05"), ("0", "₹0"),
    ("100", "₹100"), ("-2000", "-₹2,000"),
])
def test_dashboards_leave_out_empty_paise(amount, text):
    assert plain_rupees(Decimal(amount)) == text
