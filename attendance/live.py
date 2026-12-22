"""Live attendance: one camera picture in, what the screen shows out."""
import time
from dataclasses import dataclass, field
from math import floor

import numpy as np
from django.conf import settings
from django.core.cache import cache
from django.utils import timezone
from django.utils.formats import date_format

from students.models import Student

from . import face_engine
from .camera import is_dark
from .enrolment import POSES
from .gallery import Gallery, cache_key, class_gallery
from .liveness import CENTRED, FRAMES_TO_LOCK, SAME_PLACE, Event, LivenessCheck, SeenFace, Step, overlap
from .models import Attendance, AttendanceSession
from .services import mark_by_face, students_of_class

# Face widths in a picture that is 640 wide.
PICTURE_WIDTH = 640
MIN_WIDTH_ONE = 80
MIN_WIDTH_GROUP = 40

STRANGER_FRAMES = 5  # a known face can be missed for a frame or two
ROWS_KEPT = 50
FAILURES_BEFORE_HELP = 3
PAUSE_SECONDS = 3
READING_SECONDS = 2.5
KEEP_STATE_SECONDS = 60
KEEP_LISTS_SECONDS = 12 * 60 * 60

TOO_DARK = "It's too dark to see a face. Turn on a light"
FAILED = {
    Event.WRONG_WAY: "That was the other way",
    Event.TOO_SLOW: "No head turn seen in time",
    Event.SECOND_FACE: "Someone else came into view",
    Event.OTHER_FACE: "A different face came into view",
    Event.NOT_MATCHED: "The face stopped matching",
    Event.TURN_NOT_MATCHED: "The turned face didn't match",
    Event.LEFT: "The face left the picture",
    Event.JUMPED: "The face jumped to another place",
}


@dataclass
class Stranger:
    box: list[int]
    frames: int = 1
    missing: int = 0


@dataclass
class LiveState:
    check: LivenessCheck = field(default_factory=LivenessCheck)
    frames: dict[int, int] = field(default_factory=dict)  # group mode: pictures in a row per student
    strangers: list[Stranger] = field(default_factory=list)
    locked: int | None = None  # whose name is on the screen, in one by one mode
    note: dict | None = None  # a result that stays long enough to be read
    note_until: float = 0.0
    last_seen: float = 0.0

    def tell(self, now: float, message: str, tone: str = "", by_hand: bool = False) -> None:
        self.note = {"message": message, "tone": tone, "by_hand": by_hand}
        self.note_until = now + READING_SECONDS


@dataclass
class View:
    """One picture, after the faces were compared with the class."""

    session: AttendanceSession
    picture: np.ndarray
    faces: list[dict]  # near enough to use, each with "student" and "match"
    gallery: Gallery
    too_far: bool
    now: float
    marked: list[Attendance] = field(default_factory=list)
    strangers: list[dict] = field(default_factory=list)
    refused: list[dict] = field(default_factory=list)

    @property
    def nobody_registered(self) -> bool:
        return not self.gallery.owner_ids


def process_picture(session: AttendanceSession, picture: np.ndarray, now: float | None = None) -> dict:
    now = time.monotonic() if now is None else now
    key = cache_key(session.pk, "live")
    state = cache.get(key) or LiveState()
    if now - state.last_seen > PAUSE_SECONDS:
        state = LiveState()
    state.last_seen = now

    view = look(session, picture, now)
    status = one_by_one(state, view) if session.require_liveness else group(state, view)
    cache.set(key, state, KEEP_STATE_SECONDS)
    return status | {
        "faces": describe_faces(state, view),
        "marked": [describe_mark(row) for row in view.marked],
        "strangers": view.strangers,
        "refused": view.refused,
        "counts": count_marks(session),
    }


def look(session: AttendanceSession, picture: np.ndarray, now: float) -> View:
    smallest = MIN_WIDTH_ONE if session.require_liveness else MIN_WIDTH_GROUP
    found = face_engine.get_engine().faces(picture)
    near = [face for face in found if face["box"][2] * PICTURE_WIDTH / picture.shape[1] >= smallest]
    gallery = class_gallery(session)
    matches = face_engine.match(
        np.array([face["embedding"] for face in near]), gallery.embeddings, gallery.owner_ids,
        settings.FACE_MATCH_THRESHOLD, settings.FACE_MATCH_MARGIN,
    )
    faces = [face | {"student": student, "match": score} for face, (student, score) in zip(near, matches)]
    return View(session, picture, faces, gallery, len(found) > len(near), now)


def turn_match(gallery: Gallery, student: int, embedding: np.ndarray) -> float:
    """How well a turned face matches the samples this student gave while turning left and right."""
    samples = gallery.embeddings[np.array(gallery.owner_ids) == student]
    if not len(samples):
        return 0.0  # the consent was withdrawn during the check
    return max(float(sample @ embedding) for sample, pose in zip(samples, POSES) if pose != "front")


def one_by_one(state: LiveState, view: View) -> dict:
    if state.note and view.now < state.note_until:
        return state.note | {"turn": None}
    if state.note:
        state.note = state.locked = None

    turning = state.check.student if state.check.step == Step.TURN else None
    seen = [
        SeenFace(
            face["student"], face["yaw"], face["box"],
            turn_match(view.gallery, turning, face["embedding"]) if turning else 0.0,
        )
        for face in view.faces
    ]
    event = state.check.see(seen, view.now, settings.LIVENESS_TURN, settings.FACE_TURN_THRESHOLD)
    if event == Event.LOCKED:
        state.locked = state.check.student
        row = view.session.attendance.filter(student=state.locked).first()
        if row:
            state.check.start_over()
            state.tell(view.now, f"{name_of(state.locked)} is already marked {row.attendance_status.lower()}")
    elif event == Event.PASSED:
        row, created = mark_by_face(
            view.session, state.locked, view.faces[0]["match"], Attendance.Liveness.PASSED
        )
        if created:
            if settings.DEMO_MODE:
                keep_turn_score(view.session, state.locked, state.check.turn_score)
            view.marked.append(row)
            state.tell(view.now, f"Marked present: {name_of(state.locked)}", "good")
        else:
            state.tell(view.now, f"{name_of(state.locked)} is already marked {row.attendance_status.lower()}")
    elif event:
        help_now = state.check.failures >= FAILURES_BEFORE_HELP
        advice = "Mark this student by hand instead" if help_now else "Look at the camera to try again"
        if settings.DEMO_MODE:
            view.refused.append(list_refused(view.session, state.locked, event, state.check.turn_score))
        state.locked = None
        state.tell(view.now, f"{FAILED[event]}. {advice}", "wait", by_hand=help_now)
    if state.note:
        return state.note | {"turn": None}

    if state.check.step == Step.TURN:
        turn = {"direction": state.check.direction, "progress": round(state.check.progress, 2)}
        return say(f"Turn your head to your {state.check.direction}") | {"turn": turn}
    if state.check.step == Step.RETURN:
        return say("Now look back at the camera")
    if len(view.faces) > 1:
        return say("One person at a time, please", "wait")
    return watch(state, view) or say("Hold still")


def group(state: LiveState, view: View) -> dict:
    seen = {face["student"] for face in view.faces} - {None}
    state.frames = {student: state.frames.get(student, 0) + 1 for student in seen}
    for face in view.faces:
        if face["student"] and state.frames[face["student"]] == FRAMES_TO_LOCK:
            row, created = mark_by_face(
                view.session, face["student"], face["match"], Attendance.Liveness.NOT_CHECKED
            )
            if created:
                view.marked.append(row)
    problem = watch(state, view)
    if view.marked:
        names = ", ".join(name_of(row.student_id) for row in view.marked)
        state.tell(view.now, f"Marked present: {names}", "good")
    if state.note and view.now < state.note_until:
        return state.note | {"turn": None}
    if not view.faces or view.nobody_registered:
        return problem
    unknown = len(view.faces) - len(seen)
    if unknown:
        return say(f"{len(seen)} of {len(view.faces)} faces recognised", by_hand=bool(problem and problem["by_hand"]))
    return say("Everyone in view is recognised")


def watch(state: LiveState, view: View) -> dict | None:
    """What is wrong with the view, if anything. Also lists faces that belong to nobody in the class."""
    unknown = [face for face in view.faces if face["student"] is None]
    dark = [face for face in unknown if is_dark(view.picture, face["box"])]
    facing = [face for face in unknown if face not in dark and abs(face["yaw"]) < CENTRED]
    listed = follow_strangers(state, view, [] if view.nobody_registered else facing)

    if not view.faces:
        if view.too_far:
            return say("Come closer to the camera", "wait")
        return say(TOO_DARK, "wait") if is_dark(view.picture) else say("Look at the camera")
    if not unknown:
        turned_away = abs(view.faces[0]["yaw"]) >= CENTRED
        return say("Look straight at the camera") if turned_away else None
    if dark:
        return say(TOO_DARK, "wait")
    if view.nobody_registered:
        return say("Nobody in this class has a registered face. Mark them by hand", "wait", by_hand=True)
    if listed:
        return say("Face not recognised. Mark this student by hand", "wait", by_hand=True)
    return say("Look straight at the camera")


def follow_strangers(state: LiveState, view: View, faces: list[dict]) -> bool:
    """Lists an unknown face once per visit, instead of once per picture. True if one is in view."""
    left = state.strangers
    state.strangers = []
    for face in faces:
        stranger = next((old for old in left if overlap(old.box, face["box"]) > SAME_PLACE), None)
        if stranger:
            left.remove(stranger)
            stranger.box, stranger.frames, stranger.missing = face["box"], stranger.frames + 1, 0
        else:
            stranger = Stranger(face["box"])
        state.strangers.append(stranger)
        if stranger.frames == STRANGER_FRAMES:
            view.strangers.append(list_stranger(view.session, face["match"]))
    in_view = any(stranger.frames >= STRANGER_FRAMES for stranger in state.strangers)
    for stranger in left:
        stranger.missing += 1
    state.strangers += [stranger for stranger in left if stranger.missing < 3]
    return in_view


def list_stranger(session: AttendanceSession, score: float) -> dict:
    """Only the time and the closest score are kept. There is no picture to keep."""
    entry = {
        "time": date_format(timezone.localtime(), "g:i A"),
        "score": floor(max(score, 0) * 100) / 100,  # rounding up could show the limit itself
        "too_close": score >= settings.FACE_MATCH_THRESHOLD,  # like two students at once
    }
    kept = [entry, *strangers_seen(session)][:ROWS_KEPT]
    cache.set(cache_key(session.pk, "strangers"), kept, KEEP_LISTS_SECONDS)
    return entry


def strangers_seen(session: AttendanceSession) -> list[dict]:
    """Newest first. Kept in memory until the session closes or the server restarts."""
    return cache.get(cache_key(session.pk, "strangers"), [])


def keep_turn_score(session: AttendanceSession, student_id: int, score: float) -> None:
    """Only for tuning FACE_TURN_THRESHOLD, so it stays in memory like the list of strangers."""
    key = cache_key(session.pk, "turns")
    cache.set(key, cache.get(key, {}) | {student_id: round(score, 2)}, KEEP_LISTS_SECONDS)


def turn_score(row: Attendance) -> float | None:
    if not settings.DEMO_MODE:
        return None
    return cache.get(cache_key(row.session_id, "turns"), {}).get(row.student_id)


def list_refused(session: AttendanceSession, student_id: int, event: Event, score: float | None) -> dict:
    """The name is the student whose face was locked, not who the other face belongs to."""
    reason = FAILED[event][0].lower() + FAILED[event][1:]
    match = "no turn match" if score is None else f"turn match {score:.2f}"
    entry = {
        "name": name_of(student_id),
        "time": date_format(timezone.localtime(), "g:i A"),
        "text": f"Refused: {reason}, {match}",
    }
    cache.set(cache_key(session.pk, "refused"), [entry, *refused_checks(session)][:ROWS_KEPT], KEEP_LISTS_SECONDS)
    return entry


def refused_checks(session: AttendanceSession) -> list[dict]:
    """Newest first, only for tuning in demo mode. In memory, like the strangers."""
    return cache.get(cache_key(session.pk, "refused"), []) if settings.DEMO_MODE else []


def say(message: str, tone: str = "", by_hand: bool = False) -> dict:
    return {"message": message, "tone": tone, "by_hand": by_hand, "turn": None}


def name_of(student_id: int) -> str:
    return Student.objects.select_related("user").get(pk=student_id).user.name


def describe_faces(state: LiveState, view: View) -> list[dict]:
    height, width = view.picture.shape[:2]
    described = []
    for face in view.faces:
        if view.session.require_liveness:
            # A turned face may not match, but while the check runs it is still the same visit.
            checking = state.check.step != Step.WAITING and len(view.faces) == 1
            locked = state.locked if checking or face["student"] == state.locked else None
        else:
            locked = face["student"] if state.frames.get(face["student"], 0) >= FRAMES_TO_LOCK else None
        described.append({
            "box": [round(part / side, 4) for part, side in zip(face["box"], (width, height, width, height))],
            "locked": locked is not None,
            "name": name_of(locked) if locked else "",
        })
    return described


def describe_mark(row: Attendance) -> dict:
    student = Student.objects.select_related("user").get(pk=row.student_id)
    return {
        "id": student.pk,
        "name": student.user.name,
        "roll": student.roll_number,
        "status": row.attendance_status,
        "method": row.recognition_method,
        "score": row.confidence_score and round(row.confidence_score, 2),
        "turn_score": turn_score(row),
        "liveness": row.liveness_passed,
        "time": date_format(timezone.localtime(row.recorded_date), "g:i A"),
    }


def count_marks(session: AttendanceSession) -> dict:
    return {
        "present": session.attendance.filter(attendance_status=Attendance.Mark.PRESENT).count(),
        "class": students_of_class(session.subject, session.section).count(),
    }
