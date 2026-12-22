"""Consent, the encrypted files, and who is compared with whom."""
import numpy as np
import pytest
from cryptography.fernet import Fernet
from django.core.cache import cache

from attendance import face_store
from attendance.face_store import FaceFileError
from attendance.gallery import cache_key, class_gallery, find_other_owner
from attendance.models import FaceConsent, StudentFace
from attendance.services import AttendanceError, close_session, give_consent, register_face, withdraw_consent
from core.models import AuditLog
from students.services import set_student_status

from .made_up import person

pytestmark = pytest.mark.django_db


def files(folder):
    return sorted((folder / "faces").glob("*"))


def test_encrypted_numbers_come_back_the_same_and_cannot_be_read_in_the_file(private_folder):
    samples = np.stack([person(1), person(2)])
    path = face_store.save(samples)
    assert np.array_equal(face_store.load(path), samples)

    (file,) = files(private_folder)
    content = file.read_bytes()
    assert samples.astype("<f4").tobytes() not in content and samples[0].tobytes()[:16] not in content
    assert Fernet.generate_key().decode() not in path and path.startswith("faces/") and path.endswith(".bin")


def test_a_file_from_another_key_or_a_missing_file_has_its_own_error(private_folder, settings):
    path = face_store.save(np.stack([person(1)]))
    settings.FACE_KEY = Fernet.generate_key().decode()
    with pytest.raises(FaceFileError):
        face_store.load(path)
    with pytest.raises(FaceFileError):
        face_store.load("faces/gone.bin")


def test_no_consent_means_no_registration(student, admin, private_folder):
    with pytest.raises(AttendanceError, match="consent"):
        register_face(student, [person(1)] * 5, by=admin)
    give_consent(student, by=admin)
    withdraw_consent(student, by=admin)
    with pytest.raises(AttendanceError, match="consent"):
        register_face(student, [person(1)] * 5, by=admin)
    assert not StudentFace.objects.exists() and files(private_folder) == []


def test_giving_consent_twice_keeps_one_record(student, admin):
    assert give_consent(student, by=admin) == give_consent(student, by=admin)
    consent = FaceConsent.objects.get()
    assert (consent.recorded_by, consent.withdrawn_date) == (admin, None)
    assert AuditLog.objects.filter(action="Consent given").count() == 1


def test_withdrawing_consent_deletes_the_file(student, admin, enrol, private_folder):
    face = enrol(student, 1)
    assert len(files(private_folder)) == 1
    withdraw_consent(student, by=admin)
    assert files(private_folder) == []
    face.refresh_from_db()
    assert (face.status, face.face_embedding_path) == ("Inactive", "")
    assert FaceConsent.objects.get().withdrawn_date
    assert AuditLog.objects.filter(action="Consent withdrawn").count() == 1


def test_registering_again_replaces_the_old_file(student, admin, enrol, private_folder):
    enrol(student, 1)
    face = register_face(student, [person(2)] * 5, by=admin)
    assert [file.name for file in files(private_folder)] == [face.face_embedding_path.removeprefix("faces/")]
    assert list(StudentFace.objects.values_list("status", flat=True).order_by("pk")) == ["Inactive", "Active"]


def test_a_failed_save_leaves_the_old_face_and_no_new_file(student, admin, enrol, private_folder, monkeypatch):
    enrol(student, 1)
    before = files(private_folder)

    def fail(*args, **kwargs):
        raise RuntimeError("disk full")

    monkeypatch.setattr("attendance.services.record_audit", fail)
    with pytest.raises(RuntimeError):
        register_face(student, [person(2)] * 5, by=admin)
    assert files(private_folder) == before and StudentFace.objects.get().status == "Active"


def test_audit_rows_never_hold_face_numbers(student, enrol):
    enrol(student, 1)
    row = AuditLog.objects.get(action="Face enrolled")
    assert row.new_value == {"samples": 5}


def test_only_active_students_of_this_class_with_consent_are_compared(
    session, student, admin, course, add_student, enrol
):
    enrol(student, 1)
    enrol(add_student("CS2", section="B"), 2)
    enrol(add_student("CS3", semester=1), 3)
    away = add_student("CS4")
    enrol(away, 4)
    set_student_status(away, active=False, by=admin)
    no_consent = add_student("CS5")
    StudentFace.objects.create(student=no_consent, face_embedding_path=face_store.save(np.stack([person(5)])))

    gallery = class_gallery(session)
    assert set(gallery.owner_ids) == {student.pk} and gallery.embeddings.shape == (5, 128)


def test_files_are_read_once_and_again_after_any_change(session, student, admin, add_student, enrol, monkeypatch):
    reads = []
    real = face_store.load
    monkeypatch.setattr(face_store, "load", lambda path: reads.append(path) or real(path))
    enrol(student, 1)
    class_gallery(session)
    class_gallery(session)
    assert len(reads) == 1

    other = add_student("CS2")
    enrol(other, 2)
    assert set(class_gallery(session).owner_ids) == {student.pk, other.pk}
    set_student_status(other, active=False, by=admin)
    assert set(class_gallery(session).owner_ids) == {student.pk}
    withdraw_consent(student, by=admin)
    assert len(class_gallery(session).owner_ids) == 0


def test_closing_and_withdrawing_drop_the_copy_in_memory(session, student, admin, enrol):
    enrol(student, 1)
    class_gallery(session)
    assert cache.get(cache_key(session.pk))
    withdraw_consent(student, by=admin)
    assert cache.get(cache_key(session.pk)) is None

    enrol(student, 1)
    class_gallery(session)
    close_session(session)
    assert cache.get(cache_key(session.pk)) is None


def test_a_face_file_that_cannot_be_read_is_counted_not_hidden(session, student, add_student, enrol, settings):
    enrol(student, 1)
    settings.FACE_KEY = Fernet.generate_key().decode()
    other = add_student("CS2")
    enrol(other, 2)
    gallery = class_gallery(session)
    assert set(gallery.owner_ids) == {other.pk} and gallery.unreadable == 1


def test_a_face_that_already_belongs_to_someone_else_is_found(student, add_student, enrol, settings):
    other = add_student("CS2")
    enrol(other, 2)
    samples = np.stack([person(2, noise=0.4)] * 5)
    owner, score = find_other_owner(student, samples)
    assert owner == other and score > settings.FACE_MATCH_THRESHOLD
    assert find_other_owner(other, samples) is None  # their own old face doesn't count
    assert find_other_owner(student, np.stack([person(7)] * 5)) is None
