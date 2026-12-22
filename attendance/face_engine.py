import threading
from functools import cache

import cv2
import numpy as np
from django.conf import settings

DETECTOR = "face_detection_yunet_2023mar.onnx"
RECOGNIZER = "face_recognition_sface_2021dec.onnx"


class FaceModelsMissing(Exception):
    """The message is safe to show to the Admin."""


@cache
def get_engine() -> "FaceEngine":
    """Loaded when it is first needed, so migrations and most tests work without the models."""
    folder = settings.PRIVATE_DIR / "models"
    if not all((folder / name).exists() for name in (DETECTOR, RECOGNIZER)):
        raise FaceModelsMissing("The face models are missing. Run python manage.py download_models, then try again.")
    return FaceEngine(folder / DETECTOR, folder / RECOGNIZER)


class FaceEngine:
    """YuNet finds faces, SFace turns each one into a 128-number embedding."""

    def __init__(self, detector_path, recognizer_path, min_score=0.85):
        self._det = cv2.FaceDetectorYN.create(str(detector_path), "", (320, 320), min_score, 0.3, 50)
        self._rec = cv2.FaceRecognizerSF.create(str(recognizer_path), "")
        self._lock = threading.Lock()  # OpenCV objects keep state; Django serves requests in threads

    def faces(self, bgr):
        h, w = bgr.shape[:2]
        with self._lock:
            self._det.setInputSize((w, h))  # must match the frame or OpenCV raises
            _, rows = self._det.detect(bgr)
            if rows is None:
                return []
            out = []
            for r in rows:
                v = self._rec.feature(self._rec.alignCrop(bgr, r)).flatten().astype(np.float32)
                out.append({"box": [int(x) for x in r[:4]], "score": float(r[14]),
                            "yaw": yaw(r), "embedding": v / np.linalg.norm(v)})
            return out


def yaw(row):
    """Nose position between the eyes. About 0 facing the camera, positive when the
    person turns to their own left (in an unmirrored frame)."""
    right_eye_x, left_eye_x, nose_x = row[4], row[6], row[8]
    return float((nose_x - (right_eye_x + left_eye_x) / 2) / max(abs(left_eye_x - right_eye_x), 1e-6))


def match(embeddings, gallery, owner_ids, threshold, margin):
    """
    embeddings: (faces, 128); gallery: (samples, 128); owner_ids: student id per gallery row.
    Returns one (student_id or None, score) per face. A student is used at most once per frame.
    """
    results = [(None, 0.0)] * len(embeddings)
    if not len(embeddings) or not len(gallery):
        return results
    owner_ids = np.asarray(owner_ids)
    students = np.unique(owner_ids)
    sims = np.asarray(embeddings) @ np.asarray(gallery).T
    per_student = np.stack([sims[:, owner_ids == s].max(axis=1) for s in students], axis=1)
    claims = []
    for i, row in enumerate(per_student):
        order = np.argsort(row)[::-1]
        best = float(row[order[0]])
        second = float(row[order[1]]) if len(order) > 1 else -1.0
        results[i] = (None, best)
        if best >= threshold and best - second >= margin:
            claims.append((best, i, int(students[order[0]])))
    used = set()
    for best, i, student in sorted(claims, reverse=True):
        if student not in used:
            used.add(student)
            results[i] = (student, best)
    return results
