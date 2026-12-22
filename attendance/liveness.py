"""Asks for a random head turn, so a photo held in front of the camera isn't marked.

It doesn't stop a video of the student turning their head, or a good mask.
"""
import secrets
from dataclasses import dataclass
from enum import Enum

FRAMES_TO_LOCK = 3
CENTRED = 0.12
SECONDS_PER_STEP = 6
MISSING_FRAMES_ALLOWED = 2  # the detector can lose a moving face for a moment


class Step(Enum):
    WAITING = "waiting"
    TURN = "turn"
    RETURN = "return"


class Event(Enum):
    LOCKED = "locked"
    PASSED = "passed"
    WRONG_WAY = "wrong way"
    TOO_SLOW = "too slow"
    SECOND_FACE = "second face"
    OTHER_FACE = "other face"
    LEFT = "left"


@dataclass
class SeenFace:
    student: int | None
    yaw: float


@dataclass
class LivenessCheck:
    step: Step = Step.WAITING
    student: int | None = None
    frames: int = 0
    direction: str = ""  # the person's own left or right
    progress: float = 0.0  # how much of the asked turn is done, from 0 to 1
    deadline: float = 0.0
    missing: int = 0
    failures: int = 0  # in a row, for the same student
    failed_student: int | None = None

    def see(self, faces: list[SeenFace], now: float, turn_limit: float) -> Event | None:
        if self.step == Step.WAITING:
            return self._wait(faces, now)
        if len(faces) > 1:
            return self._fail(Event.SECOND_FACE)
        if now > self.deadline:
            return self._fail(Event.TOO_SLOW)
        if not faces:
            self.missing += 1
            return self._fail(Event.LEFT) if self.missing > MISSING_FRAMES_ALLOWED else None
        self.missing = 0
        if self.step == Step.TURN:
            return self._turn(faces[0], now, turn_limit)
        return self._return(faces[0])

    def _wait(self, faces: list[SeenFace], now: float) -> Event | None:
        face = faces[0] if len(faces) == 1 else None
        if not face or face.student is None or abs(face.yaw) >= CENTRED:
            self.student, self.frames = None, 0
            return None
        self.frames = self.frames + 1 if face.student == self.student else 1
        self.student = face.student
        if self.frames < FRAMES_TO_LOCK:
            return None
        if self.failed_student != self.student:
            self.failures, self.failed_student = 0, None
        self.step, self.direction = Step.TURN, secrets.choice(["left", "right"])
        self.progress, self.missing, self.deadline = 0.0, 0, now + SECONDS_PER_STEP
        return Event.LOCKED

    def _turn(self, face: SeenFace, now: float, turn_limit: float) -> Event | None:
        # A turned face scores lower, so who it is gets checked again when it comes back.
        turned = face.yaw if self.direction == "left" else -face.yaw
        self.progress = min(max(turned / turn_limit, 0.0), 1.0)
        if turned <= -turn_limit:
            return self._fail(Event.WRONG_WAY)
        if turned >= turn_limit:
            self.step, self.deadline = Step.RETURN, now + SECONDS_PER_STEP
        return None

    def _return(self, face: SeenFace) -> Event | None:
        if abs(face.yaw) >= CENTRED or face.student is None:
            return None
        if face.student != self.student:
            return self._fail(Event.OTHER_FACE)
        self.failures, self.failed_student = 0, None
        self.start_over()
        return Event.PASSED

    def _fail(self, event: Event) -> Event:
        self.failures += 1
        self.failed_student = self.student
        self.start_over()
        return event

    def start_over(self) -> None:
        self.step, self.student, self.frames, self.direction, self.progress = Step.WAITING, None, 0, "", 0.0
