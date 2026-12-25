from django.db import transaction

from accounts.models import User
from core.models import AuditLog, Status
from core.services import record_changes

from .models import Course, Department, Subject

STATUS_ACTIONS = {
    Department: (AuditLog.Action.DEPARTMENT_ACTIVATED, AuditLog.Action.DEPARTMENT_DEACTIVATED),
    Course: (AuditLog.Action.COURSE_ACTIVATED, AuditLog.Action.COURSE_DEACTIVATED),
    Subject: (AuditLog.Action.SUBJECT_ACTIVATED, AuditLog.Action.SUBJECT_DEACTIVATED),
}


@transaction.atomic
def set_status(record, status: str, *, by: User) -> None:
    """Also for questions, which are not in the audit log."""
    old_status, record.status = record.status, status
    record.save(update_fields=["status"])
    if type(record) in STATUS_ACTIONS:
        activated, deactivated = STATUS_ACTIONS[type(record)]
        action = activated if status == Status.ACTIVE else deactivated
        record_changes(by, action, record, {"status": old_status}, {"status": status})


@transaction.atomic
def save_subject(subject: Subject, *, by: User) -> None:
    """New marks change who passes, so they are logged."""
    old = Subject.objects.values("maximum_marks", "pass_marks").get(pk=subject.pk)
    subject.save()
    record_changes(by, AuditLog.Action.SUBJECT_MARKS_CHANGED, subject, old, {name: getattr(subject, name) for name in old})
