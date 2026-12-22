"""Checks on one camera picture. Pictures stay in memory: nothing here writes one to disk or to a log."""
import io
import time

import cv2
import numpy as np
from django.core.cache import cache
from PIL import Image

MAX_PICTURE_BYTES = 1024 * 1024
MAX_SIDE = 1920
PICTURES_PER_SECOND = 8

# Start values, measured on drawn faces. Real cameras may need others.
DARK = 40  # average brightness of a face, from 0 to 255
BLURRY = 45


class BadPicture(Exception):
    """Not a usable JPEG."""


def read_picture(content: bytes) -> np.ndarray:
    try:
        # Only reads the header, because a small file can unpack to a huge picture.
        header = Image.open(io.BytesIO(content), formats=["JPEG"])
    except (OSError, Image.DecompressionBombError) as error:
        raise BadPicture("The camera picture can't be read.") from error
    if max(header.size) > MAX_SIDE:
        raise BadPicture("The camera picture is too large.")
    if not content.rstrip(b"\0").endswith(b"\xff\xd9"):
        raise BadPicture("The camera picture arrived incomplete.")
    picture = cv2.imdecode(np.frombuffer(content, np.uint8), cv2.IMREAD_COLOR)
    if picture is None:
        raise BadPicture("The camera picture can't be read.")
    return picture


def within_rate(sender: str) -> bool:
    key = f"pictures:{sender}:{int(time.time())}"
    cache.add(key, 0, timeout=5)
    return cache.incr(key) <= PICTURES_PER_SECOND


def grey_face(picture: np.ndarray, box: list[int] | None) -> np.ndarray:
    grey = cv2.cvtColor(picture, cv2.COLOR_BGR2GRAY)
    if not box:
        return grey
    x, y, width, height = box  # can reach outside the picture
    return grey[max(y, 0):y + height, max(x, 0):x + width]


def is_dark(picture: np.ndarray, box: list[int] | None = None) -> bool:
    return float(grey_face(picture, box).mean()) < DARK


def is_blurry(picture: np.ndarray, box: list[int]) -> bool:
    """One size and one brightness for every face, so only the sharpness is left to compare."""
    face = cv2.resize(grey_face(picture, box), (112, 112), interpolation=cv2.INTER_AREA).astype(np.float64)
    face *= 128 / max(face.mean(), 1)
    return float(cv2.Laplacian(face, cv2.CV_64F).var()) < BLURRY
