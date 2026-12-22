from django.conf import settings
from django.core.validators import MinValueValidator
from django.db import models
from django.db.models import Q

from academics.models import Subject
from core.models import Status
from students.models import Student


class FaceConsent(models.Model):
    student = models.ForeignKey(Student, on_delete=models.PROTECT, related_name="face_consents")
    given_date = models.DateTimeField()
    withdrawn_date = models.DateTimeField(null=True, blank=True)
    recorded_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    consent_version = models.CharField(max_length=20)

    class Meta:
        db_table = "face_consents"
        constraints = [
            models.UniqueConstraint(
                fields=["student"], condition=Q(withdrawn_date__isnull=True), name="one_current_consent_per_student"
            ),
        ]


class StudentFace(models.Model):
    student = models.ForeignKey(Student, on_delete=models.PROTECT, related_name="faces")
    face_embedding_path = models.CharField(max_length=255)
    registered_date = models.DateTimeField(auto_now_add=True)
    status = models.CharField(max_length=10, choices=Status, default=Status.ACTIVE)

    class Meta:
        db_table = "student_faces"
        constraints = [
            models.UniqueConstraint(
                fields=["student"], condition=Q(status=Status.ACTIVE), name="one_active_face_per_student"
            ),
        ]


class AttendanceSession(models.Model):
    class State(models.TextChoices):
        OPEN = "Open"
        CLOSED = "Closed"

    class Source(models.TextChoices):
        CAMERA = "Camera"
        MANUAL = "Manual"
        EXCEL = "Excel"

    subject = models.ForeignKey(Subject, on_delete=models.PROTECT, related_name="attendance_sessions")
    semester = models.PositiveSmallIntegerField(validators=[MinValueValidator(1)])
    section = models.CharField(max_length=10)
    session_date = models.DateField()
    start_time = models.TimeField(null=True, blank=True)
    status = models.CharField(max_length=10, choices=State, default=State.OPEN)
    source = models.CharField(max_length=10, choices=Source, default=Source.CAMERA)
    require_liveness = models.BooleanField(default=True)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")

    class Meta:
        db_table = "attendance_sessions"
        indexes = [models.Index(fields=["subject", "session_date"], name="session_subject_date_idx")]

    def __str__(self):
        return f"{self.subject.subject_code} {self.section} {self.session_date}"


class Attendance(models.Model):
    class Mark(models.TextChoices):
        PRESENT = "Present"
        ABSENT = "Absent"

    class Method(models.TextChoices):
        FACE = "Face"
        MANUAL = "Manual"
        EXCEL = "Excel"

    class Liveness(models.TextChoices):
        PASSED = "Yes"
        FAILED = "No"
        NOT_CHECKED = "Not checked", "Not checked"

    student = models.ForeignKey(Student, on_delete=models.PROTECT, related_name="attendance")
    session = models.ForeignKey(AttendanceSession, on_delete=models.PROTECT, related_name="attendance")
    attendance_status = models.CharField(max_length=10, choices=Mark)
    recognition_method = models.CharField(max_length=10, choices=Method)
    confidence_score = models.FloatField(null=True, blank=True)
    recorded_date = models.DateTimeField(auto_now_add=True)
    liveness_passed = models.CharField(max_length=12, choices=Liveness, default=Liveness.NOT_CHECKED)

    class Meta:
        db_table = "attendance"
        constraints = [
            models.UniqueConstraint(fields=["student", "session"], name="one_mark_per_student_and_session"),
            models.CheckConstraint(
                condition=Q(recognition_method="Face") | Q(confidence_score__isnull=True),
                name="confidence_only_for_face",
            ),
        ]
