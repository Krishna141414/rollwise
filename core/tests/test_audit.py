from decimal import Decimal

import pytest

from core.models import AuditLog
from core.services import record_audit

pytestmark = pytest.mark.django_db


def test_records_who_what_and_why(admin, subject):
    record_audit(
        admin, AuditLog.Action.MARKS_CHANGED, subject,
        old={"internal": Decimal("20.50")}, new={"internal": Decimal("21.00")}, reason="Totalling mistake",
    )
    row = AuditLog.objects.get()
    assert (row.user, row.target_type, row.target_id) == (admin, "Subject", str(subject.pk))
    assert (row.old_value, row.new_value) == ({"internal": "20.50"}, {"internal": "21.00"})
    assert row.reason == "Totalling mistake"


def test_rows_cannot_be_changed_or_deleted(admin, subject):
    row = record_audit(admin, AuditLog.Action.MARKS_CHANGED, subject)
    row.reason = "changed later"
    for attempt in (row.save, row.delete, AuditLog.objects.all().delete, lambda: AuditLog.objects.update(reason="x")):
        with pytest.raises(TypeError, match="Audit rows cannot be"):
            attempt()
    assert AuditLog.objects.get().reason == ""
