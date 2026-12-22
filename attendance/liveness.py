"""Asks for a random head turn, so a photo held in front of the camera isn't marked.

The turned face has to match the same student, so nobody else can turn their head for a photo.

It doesn't stop a video of the student turning their head, or a good mask.
"""
import secrets
from dataclasses import dataclass
from enum import Enum

FRAMES_TO_LOCK = 3
CENTRED = 0.12
SECONDS_PER_STEP = 6
STRAIGHT_FRAMES_TO_FAIL = 2  # nearly straight faces during the turn that aren't the locked student
TURNED_FRAMES_TO_FAIL = 5  # fully turned faces that don't match
SAME_PLACE = 0.3  # how much of the face box has to overlap from one picture to the next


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
    NOT_MATCHED = "not matched"
    TURN_NOT_MATCHED = "turn not matched"
    LEFT = "left"
    JUMPED = "jumped"


@dataclass
class SeenFace:
    student: int | None  # by the normal limit, compared with the whole class
    yaw: float
    box: list[int]
    turn_match: float = 0.0  # against the left and right samples of the locked student


@dataclass
class LivenessCheck:
    step: Step = Step.WAITING
    student: int | None = None
    frames: int = 0
    direction: str = ""  # the person's own left or right
    progress: float = 0.0  # how much of the asked turn is done, from 0 to 1
    deadline: float = 0.0
    box: list[int] | None = None  # where the face was in the last picture
    straight_misses: int = 0
    turned_misses: int = 0
    turn_score: float | None = None  # the best match of a fully turned face in this check
    failures: int = 0  # in a row, for the same student
    failed_student: int | None = None

    def see(self, faces: list[SeenFace], now: float, turn_limit: float, turn_threshold: float) -> Event | None:
        if self.step == Step.WAITING:
            return self._wait(faces, now)
        if len(faces) > 1:
            return self._fail(Event.SECOND_FACE)
        if now > self.deadline:
            return self._fail(Event.TOO_SLOW)
        # Faces can be swapped while nobody is in view or between two places, so both start the check again.
        if not faces:
            return self._fail(Event.LEFT)
        face, last_box = faces[0], self.box
        self.box = face.box
        if self.step == Step.TURN and abs(face.yaw) >= turn_limit:
            self.turn_score = max(face.turn_match, self.turn_score or 0.0)
        if overlap(last_box, face.box) < SAME_PLACE:
            return self._fail(Event.JUMPED)
        if face.student not in (None, self.student):
            return self._fail(Event.OTHER_FACE)
        if self.step == Step.TURN:
            return self._turn(face, now, turn_limit, turn_threshold)
        return self._return(face)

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
        self.box, self.straight_misses, self.turned_misses, self.turn_score = face.box, 0, 0, None
        self.progress, self.deadline = 0.0, now + SECONDS_PER_STEP
        return Event.LOCKED

    def _turn(self, face: SeenFace, now: float, turn_limit: float, turn_threshold: float) -> Event | None:
        if abs(face.yaw) < CENTRED:
            self.straight_misses = 0 if face.student else self.straight_misses + 1
            if self.straight_misses >= STRAIGHT_FRAMES_TO_FAIL:
                return self._fail(Event.NOT_MATCHED)
        turned = face.yaw if self.direction == "left" else -face.yaw
        self.progress = min(max(turned / turn_limit, 0.0), 1.0)
        if turned <= -turn_limit:
            return self._fail(Event.WRONG_WAY)
        if turned < turn_limit:
            return None
        # A turned face scores lower, so it has its own limit.
        if face.turn_match >= turn_threshold:
            self.step, self.deadline = Step.RETURN, now + SECONDS_PER_STEP
            return None
        self.turned_misses += 1
        return self._fail(Event.TURN_NOT_MATCHED) if self.turned_misses >= TURNED_FRAMES_TO_FAIL else None

    def _return(self, face: SeenFace) -> Event | None:
        if abs(face.yaw) >= CENTRED or face.student is None:
            return None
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


def overlap(first: list[int], second: list[int]) -> float:
    width = min(first[0] + first[2], second[0] + second[2]) - max(first[0], second[0])
    height = min(first[1] + first[3], second[1] + second[3]) - max(first[1], second[1])
    shared = max(width, 0) * max(height, 0)
    return shared / (first[2] * first[3] + second[2] * second[3] - shared)
