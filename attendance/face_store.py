"""The only place that reads or writes face files. They hold encrypted numbers, never a photo."""
import uuid

import numpy as np
from cryptography.fernet import Fernet, InvalidToken
from django.conf import settings

NUMBERS_PER_FACE = 128
STORED_AS = np.dtype("<f4")  # the same bytes on every computer


class FaceFileError(Exception):
    """The file is gone or was encrypted with another FACE_KEY."""


def save(embeddings: np.ndarray) -> str:
    """Returns the path to keep in the database, inside the private folder."""
    path = f"faces/{uuid.uuid4()}.bin"
    file = settings.PRIVATE_DIR / path
    file.parent.mkdir(parents=True, exist_ok=True)
    file.write_bytes(Fernet(settings.FACE_KEY).encrypt(np.asarray(embeddings, STORED_AS).tobytes()))
    return path


def load(path: str) -> np.ndarray:
    try:
        content = Fernet(settings.FACE_KEY).decrypt((settings.PRIVATE_DIR / path).read_bytes())
    except (OSError, InvalidToken) as error:
        raise FaceFileError(f"{path} can't be read.") from error
    return np.frombuffer(content, STORED_AS).reshape(-1, NUMBERS_PER_FACE).astype(np.float32)


def delete(path: str) -> None:
    (settings.PRIVATE_DIR / path).unlink(missing_ok=True)
