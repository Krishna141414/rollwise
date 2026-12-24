"""Money is always a Decimal with whole paise. Nothing here accepts a float."""
from decimal import Decimal

PAISA = Decimal("0.01")
ZERO = Decimal("0.00")


def is_whole_paise(amount: Decimal) -> bool:
    if not isinstance(amount, Decimal):
        raise TypeError(f"Money has to be a Decimal, not {type(amount).__name__}.")
    return amount == amount.quantize(PAISA)


def rupees(amount: Decimal) -> str:
    """₹1,25,000.00: the last three digits together, then groups of two."""
    if not isinstance(amount, Decimal):
        raise TypeError(f"Money has to be a Decimal, not {type(amount).__name__}.")
    whole, paise = f"{abs(amount):.2f}".split(".")
    return f"{'-' if amount < 0 else ''}₹{group_digits(whole)}.{paise}"


def plain_rupees(amount: Decimal) -> str:
    """₹1,25,000 for the dashboards. The paise only show when there are any."""
    return rupees(amount).removesuffix(".00")


def group_digits(whole: str) -> str:
    rest, groups = whole[:-3], [whole[-3:]]
    while rest:
        rest, group = rest[:-2], rest[-2:]
        groups.insert(0, group)
    return ",".join(groups)
