from django.conf import settings
from django.core.serializers.json import DjangoJSONEncoder
from django.db import models


class Status(models.TextChoices):
    ACTIVE = "Active"
    INACTIVE = "Inactive"


class AuditLogQuerySet(models.QuerySet):
    def update(self, **kwargs):
        raise TypeError("Audit rows cannot be changed.")

    def delete(self):
        raise TypeError("Audit rows cannot be deleted.")


class AuditLog(models.Model):
    class Action(models.TextChoices):
        ATTENDANCE_CORRECTED = "Attendance corrected", "Attendance corrected"
        FEE_STRUCTURE_CHANGED = "Fee structure changed", "Fee structure changed"
        FEE_ASSIGNED = "Fee assigned", "Fee assigned"
        CONCESSION_CHANGED = "Concession changed", "Concession changed"
        DUE_DATES_CHANGED = "Due dates changed", "Due dates changed"
        PAYMENT_RECORDED = "Payment recorded", "Payment recorded"
        PAPER_APPROVED = "Question paper approved", "Question paper approved"
        PAPER_DELETED = "Question paper deleted", "Question paper deleted"
        MARKS_CHANGED = "Marks changed", "Marks changed"
        GRADE_RULE_CHANGED = "Grade rule changed", "Grade rule changed"
        STUDENT_ACTIVATED = "Student activated", "Student activated"
        STUDENT_DEACTIVATED = "Student deactivated", "Student deactivated"
        STUDENT_CHANGED = "Student record changed", "Student record changed"
        PASSWORD_RESET = "Password reset", "Password reset"
        DEPARTMENT_ACTIVATED = "Department activated", "Department activated"
        DEPARTMENT_DEACTIVATED = "Department deactivated", "Department deactivated"
        COURSE_ACTIVATED = "Course activated", "Course activated"
        COURSE_DEACTIVATED = "Course deactivated", "Course deactivated"
        SUBJECT_ACTIVATED = "Subject activated", "Subject activated"
        SUBJECT_DEACTIVATED = "Subject deactivated", "Subject deactivated"
        SUBJECT_MARKS_CHANGED = "Subject marks changed", "Subject marks changed"
        FACE_ENROLLED = "Face enrolled", "Face enrolled"
        CONSENT_GIVEN = "Consent given", "Consent given"
        CONSENT_WITHDRAWN = "Consent withdrawn", "Consent withdrawn"
        EXCEL_IMPORTED = "Excel imported", "Excel imported"

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="audit_logs")
    action = models.CharField(max_length=40, choices=Action)
    target_type = models.CharField(max_length=50)
    target_id = models.CharField(max_length=50, blank=True)
    old_value = models.JSONField(null=True, encoder=DjangoJSONEncoder)
    new_value = models.JSONField(null=True, encoder=DjangoJSONEncoder)
    reason = models.TextField(blank=True)
    created_date = models.DateTimeField(auto_now_add=True, db_index=True)

    objects = AuditLogQuerySet.as_manager()

    class Meta:
        db_table = "audit_logs"
        ordering = ["-created_date", "-id"]

    def __str__(self):
        return f"{self.action}: {self.target_type} {self.target_id}"

    def save(self, *args, **kwargs):
        if self.pk:
            raise TypeError("Audit rows cannot be changed.")
        super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise TypeError("Audit rows cannot be deleted.")
