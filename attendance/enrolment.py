"""Registering a face: five good samples, checked one by one."""
import time
from dataclasses import dataclass, field

import numpy as np
from django.core.cache import cache

from accounts.models import User
from students.models import Student

from . import face_engine
from .camera import is_blurry, is_dark
from .gallery import find_other_owner
from .liveness import CENTRED
from .services import AttendanceError, register_face, require_consent

POSES = ["front", "left", "right", "front", "front"]
SAMPLES_NEEDED = len(POSES)
INSTRUCTIONS = [
    "Look straight at the camera",
    "Turn your head a little to your left",
    "Turn your head a little to your right",
    "Look straight at the camera again",
    "Keep looking straight. One more",
]
SLIGHT_TURN = 0.15
TOO_FAR_TURNED = 0.5
MIN_SCORE = 0.9
MIN_WIDTH = 120
SAME_PERSON = 0.363  # OpenCV's own limit for two photos of one person
SECONDS_BETWEEN_SAMPLES = 0.6  # the same moment twice would teach the app nothing
KEEP_SECONDS = 5 * 60


@dataclass
class Samples:
    faces: list[np.ndarray] = field(default_factory=list)
    last_taken: float = 0.0


def cache_key(student: Student, by: User) -> str:
    return f"samples:{student.pk}:{by.pk}"


def take_sample(
    student: Student, picture: np.ndarray, *, by: User, start: bool = False, now: float | None = None
) -> dict:
    """Looks at one picture and says what comes next. The fifth good one registers the face."""
    require_consent(student)
    now = time.monotonic() if now is None else now
    samples = Samples() if start else cache.get(cache_key(student, by)) or Samples()
    if len(samples.faces) == SAMPLES_NEEDED:
        samples = Samples()  # an earlier warning was left without an answer
    pose = POSES[len(samples.faces)]
    found = face_engine.get_engine().faces(picture)
    problem = find_problem(picture, found) or wrong_pose(pose, found[0]["yaw"]) or other_person(samples, found[0])
    if not problem and now - samples.last_taken >= SECONDS_BETWEEN_SAMPLES:
        samples.faces.append(found[0]["embedding"])
        samples.last_taken = now
    cache.set(cache_key(student, by), samples, KEEP_SECONDS)
    return describe(student, samples, picture, found, problem, by)


def find_problem(picture: np.ndarray, found: list[dict]) -> str:
    if not found:
        return "It's too dark. Turn on a light" if is_dark(picture) else "No face in the picture. Look at the camera"
    if len(found) > 1:
        return "More than one face. Only the student should be in the picture"
    face = found[0]
    if face["box"][2] < MIN_WIDTH:
        return "Too far away. Come closer to the camera"
    if is_dark(picture, face["box"]):
        return "It's too dark. Turn on a light"
    if face["score"] < MIN_SCORE:
        return "The face isn't clear. Move hair and hands away from it"
    if is_blurry(picture, face["box"]):
        return "The picture is blurry. Hold still"
    return ""


def wrong_pose(pose: str, yaw: float) -> str:
    if pose == "front":
        return "" if abs(yaw) < CENTRED else INSTRUCTIONS[0]
    turned = yaw if pose == "left" else -yaw
    if turned > TOO_FAR_TURNED:
        return "That is too far. Turn back a little"
    return "" if turned >= SLIGHT_TURN else INSTRUCTIONS[POSES.index(pose)]


def other_person(samples: Samples, face: dict) -> str:
    if samples.faces and float(samples.faces[0] @ face["embedding"]) < SAME_PERSON:
        return "This looks like a different person. Start again if the student has changed"
    return ""


def describe(student: Student, samples: Samples, picture: np.ndarray, found: list[dict], problem: str, by: User) -> dict:
    taken = len(samples.faces)
    height, width = picture.shape[:2]
    answer = {
        "taken": taken,
        "done": False,
        "problem": bool(problem),
        "tone": "wait" if problem and problem not in INSTRUCTIONS else "",
        "message": problem,
        "turn": None,
        "looks_like": None,
        "faces": [
            {"box": [round(part / side, 4) for part, side in zip(face["box"], (width, height, width, height))]}
            for face in found
        ],
    }
    if taken < SAMPLES_NEEDED:
        pose = POSES[taken]
        answer["message"] = problem or INSTRUCTIONS[taken]
        if pose != "front":
            turned = found[0]["yaw"] * (1 if pose == "left" else -1) if len(found) == 1 else 0
            answer["turn"] = {"direction": pose, "progress": round(min(max(turned / SLIGHT_TURN, 0), 1), 2)}
        return answer

    other = find_other_owner(student, np.stack(samples.faces))
    if other:
        answer["looks_like"] = {"name": other[0].user.name, "roll": other[0].roll_number}
        answer["message"] = f"This face looks like {other[0].user.name}"
        return answer
    finish(student, samples, by=by)
    return answer | {"done": True, "message": "Face registered"}


def finish(student: Student, samples: Samples, *, by: User, looks_like: Student | None = None) -> None:
    register_face(student, samples.faces, by=by, looks_like=looks_like)
    cache.delete(cache_key(student, by))


def save_anyway(student: Student, *, by: User) -> None:
    """After the warning that the face looks like another student, such as a twin."""
    samples = cache.get(cache_key(student, by))
    if not samples or len(samples.faces) < SAMPLES_NEEDED:
        raise AttendanceError("The samples are gone. Start again.")
    other = find_other_owner(student, np.stack(samples.faces))
    finish(student, samples, by=by, looks_like=other[0] if other else None)
