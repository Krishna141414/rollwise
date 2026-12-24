"""The registered faces that a camera picture is compared with."""
import logging
from dataclasses import dataclass, field

import numpy as np
from django.conf import settings
from django.core.cache import cache
from django.db.models import Count, Exists, OuterRef, Q

from core.models import Status
from students.models import Student

from . import face_store
from .models import AttendanceSession, FaceConsent, StudentFace

logger = logging.getLogger(__name__)

KEEP_SECONDS = 10 * 60


@dataclass
class Gallery:
    face_ids: list[int] = field(default_factory=list)
    embeddings: np.ndarray = field(default_factory=lambda: np.empty((0, face_store.NUMBERS_PER_FACE), np.float32))
    owner_ids: list[int] = field(default_factory=list)  # one per embedding
    unreadable: int = 0


def usable_faces():
    """Registered faces of active students whose consent still stands."""
    consent = FaceConsent.objects.filter(student=OuterRef("student"), withdrawn_date__isnull=True)
    return StudentFace.objects.filter(
        Exists(consent), status=Status.ACTIVE, student__status=Status.ACTIVE
    ).order_by("pk")


def faces_by_subject(subjects) -> dict[int, dict[str, list[int]]]:
    """For each subject and section: how many students have a registered face, and how many there are."""
    has_face = Exists(usable_faces().filter(student=OuterRef("pk")))
    classes = {}
    for course, semester, section, registered, students in (
        Student.objects.filter(status=Status.ACTIVE).annotate(has_face=has_face)
        .values_list("course", "semester", "section")
        .annotate(registered=Count("pk", filter=Q(has_face=True)), students=Count("pk"))
    ):
        classes.setdefault((course, semester), {})[section] = [registered, students]
    return {
        pk: classes.get((course, semester), {})
        for pk, course, semester in subjects.values_list("pk", "course", "semester")
    }


def class_gallery(session: AttendanceSession) -> Gallery:
    """Decrypted once and kept in memory. The list of faces is checked every time, so nobody
    who withdrew, was deactivated or changed class is compared, not even once."""
    faces = list(usable_faces().filter(
        student__course=session.subject.course_id, student__semester=session.semester, student__section=session.section
    ))
    gallery = cache.get(cache_key(session.pk))
    if not gallery or gallery.face_ids != [face.pk for face in faces]:
        gallery = read_faces(faces)
    cache.set(cache_key(session.pk), gallery, KEEP_SECONDS)
    return gallery


def read_faces(faces: list[StudentFace]) -> Gallery:
    gallery = Gallery(face_ids=[face.pk for face in faces])
    parts = [gallery.embeddings]
    for face in faces:
        try:
            samples = face_store.load(face.face_embedding_path)
        except face_store.FaceFileError:
            logger.warning("Face record %s can't be read. The student has to register again.", face.pk)
            gallery.unreadable += 1
            continue
        parts.append(samples)
        gallery.owner_ids += [face.student_id] * len(samples)
    gallery.embeddings = np.concatenate(parts)
    return gallery


def find_other_owner(student: Student, samples: np.ndarray) -> tuple[Student, float] | None:
    """Someone else in the college whose registered face looks like these samples."""
    others = read_faces(list(usable_faces().exclude(student=student)))
    if not others.owner_ids:
        return None
    best_per_face = (others.embeddings @ np.asarray(samples).T).max(axis=1)
    best = int(best_per_face.argmax())
    if best_per_face[best] < settings.FACE_MATCH_THRESHOLD:
        return None
    return Student.objects.select_related("user").get(pk=others.owner_ids[best]), float(best_per_face[best])


def cache_key(session_id: int, part: str = "gallery") -> str:
    return f"attendance:{session_id}:{part}"


def forget_session(session_id: int) -> None:
    cache.delete_many([cache_key(session_id, part) for part in ("gallery", "live", "strangers", "turns", "refused")])


def forget_galleries() -> None:
    """After a face was added or deleted. Each open session reads its faces again when it needs them."""
    open_sessions = AttendanceSession.objects.filter(status=AttendanceSession.State.OPEN)
    cache.delete_many([cache_key(pk) for pk in open_sessions.values_list("pk", flat=True)])
