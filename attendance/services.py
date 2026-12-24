import numpy as np
from django.db import transaction
from django.utils import timezone

from academics.models import Subject
from accounts.models import User
from core.models import AuditLog, Status
from core.services import record_audit
from students.models import Student

from . import face_store
from .gallery import forget_galleries, forget_session
from .models import Attendance, AttendanceSession, FaceConsent, StudentFace

CONSENT_VERSION = "1"  # raise this when the consent text changes


class AttendanceError(Exception):
    """The message is safe to show to the Admin."""


# ---------- Consent and faces ----------


def current_consent(student: Student) -> FaceConsent | None:
    return student.face_consents.filter(withdrawn_date__isnull=True).first()


def current_face(student: Student) -> StudentFace | None:
    return student.faces.filter(status=Status.ACTIVE).first()


@transaction.atomic
def give_consent(student: Student, *, by: User) -> FaceConsent:
    consent = current_consent(student)
    if consent:
        return consent
    consent = FaceConsent.objects.create(
        student=student, given_date=timezone.now(), recorded_by=by, consent_version=CONSENT_VERSION
    )
    record_audit(by, AuditLog.Action.CONSENT_GIVEN, student, new={"version": CONSENT_VERSION})
    return consent


@transaction.atomic
def withdraw_consent(student: Student, *, by: User) -> None:
    """Deletes the face file at once. Past attendance stays."""
    consent = current_consent(student)
    if not consent:
        return
    consent.withdrawn_date = timezone.now()
    consent.save(update_fields=["withdrawn_date"])
    record_audit(by, AuditLog.Action.CONSENT_WITHDRAWN, student)
    old_path = retire_face(student)
    if old_path:
        face_store.delete(old_path)  # last, so if it fails the consent isn't shown as withdrawn
    forget_galleries()


def require_consent(student: Student) -> None:
    if student.status != Status.ACTIVE:
        raise AttendanceError("This student is inactive. Activate them before you register a face.")
    if not current_consent(student):
        raise AttendanceError("There is no consent for this student. Record it before you register a face.")


def register_face(
    student: Student, samples: list[np.ndarray], *, by: User, looks_like: Student | None = None
) -> StudentFace:
    """looks_like is another student with a similar face, when the Admin decided to save anyway."""
    require_consent(student)
    path = face_store.save(np.stack(samples))
    try:
        with transaction.atomic():
            old_path = retire_face(student)
            face = StudentFace.objects.create(student=student, face_embedding_path=path)
            details = {"samples": len(samples)} | ({"looks_like": looks_like.roll_number} if looks_like else {})
            record_audit(by, AuditLog.Action.FACE_ENROLLED, student, new=details)
    except Exception:
        face_store.delete(path)
        raise
    if old_path:
        face_store.delete(old_path)
    forget_galleries()
    return face


def retire_face(student: Student) -> str:
    """Returns the path of the file that is no longer needed. The caller deletes it."""
    face = current_face(student)
    if not face:
        return ""
    old_path = face.face_embedding_path
    face.status, face.face_embedding_path = Status.INACTIVE, ""
    face.save(update_fields=["status", "face_embedding_path"])
    return old_path


# ---------- Sessions and marks ----------


def students_of_class(subject: Subject, section: str):
    return Student.objects.filter(
        course=subject.course_id, semester=subject.semester, section=section, status=Status.ACTIVE
    )


@transaction.atomic
def start_session(
    subject: Subject, section: str, *, require_liveness: bool, by: User
) -> tuple[AttendanceSession, bool]:
    """Goes back to the open session if there is one, so a class can't have two at the same time."""
    already_open = AttendanceSession.objects.filter(
        subject=subject, section=section, status=AttendanceSession.State.OPEN
    ).first()
    if already_open:
        return already_open, False
    if not students_of_class(subject, section).exists():
        raise AttendanceError(f"{subject.course} semester {subject.semester} has no active students in section {section}.")
    now = timezone.localtime()
    session = AttendanceSession.objects.create(
        subject=subject, semester=subject.semester, section=section, session_date=now.date(),
        start_time=now.time().replace(microsecond=0), require_liveness=require_liveness, created_by=by,
    )
    return session, True


def require_open(session: AttendanceSession) -> None:
    """Asks the database, because the page may have been open for a while."""
    if not AttendanceSession.objects.filter(pk=session.pk, status=AttendanceSession.State.OPEN).exists():
        raise AttendanceError("This session is closed.")


@transaction.atomic
def mark_by_face(
    session: AttendanceSession, student_id: int, score: float, liveness: Attendance.Liveness
) -> tuple[Attendance, bool]:
    """Returns the mark and whether it is new. An existing mark always stays as it is."""
    require_open(session)
    return Attendance.objects.get_or_create(
        session=session,
        student_id=student_id,
        defaults={
            "attendance_status": Attendance.Mark.PRESENT,
            "recognition_method": Attendance.Method.FACE,
            "confidence_score": round(score, 4),
            "liveness_passed": liveness,
        },
    )


@transaction.atomic
def mark_by_hand(session: AttendanceSession, student: Student, status: str, reason: str, *, by: User) -> Attendance:
    """Corrects a mark, or adds one while the session is open."""
    reason = reason.strip()
    if status not in Attendance.Mark.values:
        raise AttendanceError("Choose Present or Absent.")
    if not reason:
        raise AttendanceError("Enter the reason.")
    row = session.attendance.filter(student=student).first()
    old = None
    if row:
        if row.attendance_status == status:
            raise AttendanceError(f"{student.user.name} is already marked {status.lower()}.")
        old = {"status": row.attendance_status, "method": row.recognition_method}
        if row.confidence_score is not None:
            old["score"] = row.confidence_score
    else:
        is_open = AttendanceSession.objects.filter(pk=session.pk, status=AttendanceSession.State.OPEN).exists()
        if not is_open or not students_of_class(session.subject, session.section).filter(pk=student.pk).exists():
            raise AttendanceError(f"{student.user.name} is not in this class.")
        row = Attendance(session=session, student=student)
    row.attendance_status = status
    row.recognition_method = Attendance.Method.MANUAL
    row.confidence_score = None
    row.liveness_passed = Attendance.Liveness.NOT_CHECKED
    row.save()
    new = {"status": status, "method": row.recognition_method}
    record_audit(by, AuditLog.Action.ATTENDANCE_CORRECTED, row, old=old, new=new, reason=reason)
    return row


@transaction.atomic
def close_session(session: AttendanceSession) -> int:
    """Everyone in the class without a mark becomes Absent. Returns how many."""
    require_open(session)
    missing = students_of_class(session.subject, session.section).exclude(attendance__session=session)
    absent = Attendance.objects.bulk_create(
        Attendance(
            session=session, student=student, attendance_status=Attendance.Mark.ABSENT,
            recognition_method=Attendance.Method.MANUAL,
        )
        for student in missing
    )
    session.status = AttendanceSession.State.CLOSED
    session.save(update_fields=["status"])
    forget_session(session.pk)
    return len(absent)


# ---------- Percentages ----------


def classes_needed(attended: int, conducted: int, limit: int) -> int | None:
    """Classes in a row a student has to attend to reach the limit. None when that is impossible."""
    if 100 * attended >= limit * conducted:
        return 0
    if limit >= 100:
        return None  # one missed class already rules out 100%
    return -(-(limit * conducted - 100 * attended) // (100 - limit))
