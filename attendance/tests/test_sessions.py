import pytest

from attendance.models import Attendance, AttendanceSession
from attendance.services import (
    AttendanceError, close_session, mark_by_face, mark_by_hand, start_session,
)
from core.models import AuditLog
from students.services import set_student_status

pytestmark = pytest.mark.django_db

PASSED = Attendance.Liveness.PASSED


def marks(session):
    return dict(session.attendance.values_list("student__roll_number", "attendance_status"))


def test_starting_the_same_class_twice_opens_the_first_session_again(subject, student, admin):
    first, created = start_session(subject, "A", require_liveness=True, by=admin)
    assert created and (first.semester, first.section, first.source, first.status) == (3, "A", "Camera", "Open")
    assert start_session(subject, "A", require_liveness=False, by=admin) == (first, False)
    close_session(first)
    second, created = start_session(subject, "A", require_liveness=True, by=admin)
    assert created and second != first


def test_a_class_without_students_cannot_start(subject, student, admin):
    with pytest.raises(AttendanceError, match="no active students"):
        start_session(subject, "Z", require_liveness=True, by=admin)
    assert not AttendanceSession.objects.exists()


def test_marking_the_same_student_twice_leaves_one_row(session, student):
    row, created = mark_by_face(session, student.pk, 0.81, PASSED)
    assert created and (row.attendance_status, row.recognition_method, row.confidence_score) == ("Present", "Face", 0.81)
    assert row.liveness_passed == "Yes"
    again, created = mark_by_face(session, student.pk, 0.95, PASSED)
    assert not created and again == row and Attendance.objects.count() == 1


def test_a_face_does_not_overrule_a_mark_made_by_hand(session, student, admin):
    mark_by_hand(session, student, "Absent", "Left after five minutes", by=admin)
    row, created = mark_by_face(session, student.pk, 0.9, PASSED)
    assert not created and row.attendance_status == "Absent"


def test_closing_marks_the_rest_of_only_this_section_absent(session, student, admin, add_student):
    add_student("CS2")
    add_student("CS3", section="B")
    add_student("CS4", semester=1)
    set_student_status(add_student("CS5"), active=False, by=admin)
    mark_by_face(session, student.pk, 0.8, PASSED)

    assert close_session(session) == 1

    assert marks(session) == {"0012": "Present", "CS2": "Absent"}
    absent = session.attendance.get(attendance_status="Absent")
    assert (absent.recognition_method, absent.confidence_score, absent.liveness_passed) == ("Manual", None, "Not checked")
    assert AttendanceSession.objects.get().status == "Closed"


def test_nothing_is_marked_by_face_after_closing_and_closing_twice_changes_nothing(session, student, add_student):
    close_session(session)
    late = add_student("CS2")
    with pytest.raises(AttendanceError, match="closed"):
        mark_by_face(session, late.pk, 0.9, PASSED)
    with pytest.raises(AttendanceError, match="closed"):
        close_session(session)
    assert marks(session) == {"0012": "Absent"}


def test_a_change_by_hand_needs_a_reason_and_is_audited(session, student, admin):
    mark_by_face(session, student.pk, 0.8, PASSED)
    close_session(session)
    before = AuditLog.objects.count()
    with pytest.raises(AttendanceError, match="reason"):
        mark_by_hand(session, student, "Absent", "   ", by=admin)
    assert marks(session) == {"0012": "Present"} and AuditLog.objects.count() == before

    row = mark_by_hand(session, student, "Absent", " Wrong person marked ", by=admin)

    assert (row.attendance_status, row.recognition_method, row.confidence_score) == ("Absent", "Manual", None)
    assert row.liveness_passed == "Not checked"
    audit = AuditLog.objects.first()
    assert (audit.action, audit.user, audit.reason) == ("Attendance corrected", admin, "Wrong person marked")
    assert audit.target_id == str(row.pk)
    assert audit.old_value == {"status": "Present", "method": "Face", "score": 0.8}
    assert audit.new_value == {"status": "Absent", "method": "Manual"}


def test_the_first_mark_by_hand_is_audited_too(session, student, admin):
    mark_by_hand(session, student, "Present", "No registered face", by=admin)
    audit = AuditLog.objects.get()
    assert audit.old_value is None and audit.new_value == {"status": "Present", "method": "Manual"}


def test_by_hand_refuses_the_same_status_other_classes_and_unknown_words(session, student, admin, add_student):
    mark_by_hand(session, student, "Present", "No registered face", by=admin)
    with pytest.raises(AttendanceError, match="already marked present"):
        mark_by_hand(session, student, "Present", "Again", by=admin)
    with pytest.raises(AttendanceError, match="not in this class"):
        mark_by_hand(session, add_student("CS3", section="B"), "Present", "Visiting", by=admin)
    with pytest.raises(AttendanceError, match="Present or Absent"):
        mark_by_hand(session, student, "Late", "Bus", by=admin)
    assert Attendance.objects.count() == 1


def test_someone_who_joined_after_closing_is_not_added(session, student, admin, add_student):
    close_session(session)
    with pytest.raises(AttendanceError, match="not in this class"):
        mark_by_hand(session, add_student("CS9"), "Present", "Joined today", by=admin)
