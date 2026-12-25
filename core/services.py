from django.db.models import Model

from accounts.models import User

from .models import AuditLog


def record_audit(
    user: User,
    action: AuditLog.Action,
    target: Model | str,
    *,
    old: dict | None = None,
    new: dict | None = None,
    reason: str = "",
) -> AuditLog:
    """Pass text as the target when there is no record to point at, such as an Excel import."""
    is_record = isinstance(target, Model)
    return AuditLog.objects.create(
        user=user,
        action=action,
        target_type=target._meta.object_name if is_record else target,
        target_id=str(target.pk) if is_record else "",
        old_value=old,
        new_value=new,
        reason=reason,
    )


def record_changes(user: User, action: AuditLog.Action, target: Model, old: dict, new: dict) -> None:
    """Records only the details that are different, and nothing when they are all the same."""
    changed = [key for key in old if old[key] != new[key]]
    if changed:
        record_audit(user, action, target, old={key: old[key] for key in changed}, new={key: new[key] for key in changed})
