"""How often the face matching is wrong at a given limit, on scores or on the public LFW photo pairs."""
from collections.abc import Iterator
from dataclasses import dataclass, field
from pathlib import Path

import cv2
import numpy as np


def error_rates(same, different, limit: float) -> tuple[float | None, float | None]:
    """Wrong matches (different people accepted) and missed matches (the same person refused), in percent.
    None when there is nothing to measure."""
    same, different = np.asarray(same), np.asarray(different)
    wrong = 100 * float((different >= limit).mean()) if different.size else None
    missed = 100 * float((same < limit).mean()) if same.size else None
    return wrong, missed


@dataclass
class Comparison:
    same: list[float] = field(default_factory=list)
    different: list[float] = field(default_factory=list)
    photos: int = 0
    without_face: int = 0
    left_out: int = 0  # pairs in which at least one photo has no face


def read_pairs(folder: Path) -> Iterator[tuple[Path, Path, bool]]:
    """Two photos and whether they show the same person. A line is "name 1 2" or "name 1 other_name 2"."""

    def photo(name: str, number: str) -> Path:
        return folder / "lfw_funneled" / name / f"{name}_{int(number):04}.jpg"

    for line in (folder / "pairs.txt").read_text(encoding="utf-8").splitlines():
        parts = line.split("\t")
        if len(parts) == 3:
            yield photo(parts[0], parts[1]), photo(parts[0], parts[2]), True
        elif len(parts) == 4:
            yield photo(parts[0], parts[1]), photo(parts[2], parts[3]), False


def centre_face(engine, path: Path) -> np.ndarray | None:
    """The embedding of the face nearest the centre, because other people can stand at the edge."""
    picture = cv2.imread(str(path))
    if picture is None:
        raise FileNotFoundError(f"{path.name} is missing or can't be read.")
    height, width = picture.shape[:2]

    def distance(face: dict) -> float:
        x, y, w, h = face["box"]
        return (x + w / 2 - width / 2) ** 2 + (y + h / 2 - height / 2) ** 2

    face = min(engine.faces(picture), key=distance, default=None)
    return face["embedding"] if face else None


def compare_photos(folder: Path, engine) -> Comparison:
    """Reads one photo at a time and keeps only its embedding, so memory stays small."""
    result, embeddings = Comparison(), {}
    for one, two, is_same in read_pairs(folder):
        for path in (one, two):
            if path not in embeddings:
                embeddings[path] = centre_face(engine, path)
        if embeddings[one] is None or embeddings[two] is None:
            result.left_out += 1
            continue
        (result.same if is_same else result.different).append(float(embeddings[one] @ embeddings[two]))
    result.photos = len(embeddings)
    result.without_face = sum(embedding is None for embedding in embeddings.values())
    return result
