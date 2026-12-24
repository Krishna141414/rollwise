"""How often the face matching is wrong at a given limit: on scores, on the public LFW photo pairs, or on a whole class."""
import random
from collections.abc import Iterator
from dataclasses import dataclass, field
from pathlib import Path

import cv2
import numpy as np

from .enrolment import POSES
from .face_engine import match

CLASS_SIZE = 20
PHOTOS_EACH = 10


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


@dataclass
class ClassTest:
    stranger_tries: int
    own_tries: int
    rates: list[dict]


def read_people(folder: Path) -> list[list[Path]]:
    """The first ten photos of everyone who has that many. The folder has one folder per person."""
    people = []
    for person in sorted(path for path in folder.iterdir() if path.is_dir()):
        photos = sorted((path for path in person.iterdir() if path.is_file()), key=lambda path: (len(path.name), path.name))
        if len(photos) >= PHOTOS_EACH:
            people.append(photos[:PHOTOS_EACH])
    return people


def class_test(people: list[np.ndarray], limits: list[float], margin: float, splits: int, rng: random.Random) -> ClassTest:
    """Strangers and registered students in front of a class of 20, many times with other people in the class.

    people has the embeddings of each person's photos. Each photo is tried alone, as in live attendance.
    """
    counts = {limit: {"strangers_accepted": 0, "own_missed": 0, "own_as_someone_else": 0} for limit in limits}
    stranger_tries = own_tries = 0
    for _ in range(splits):
        drawn = rng.sample(people, 2 * CLASS_SIZE)
        tries, gallery, owners = [], [], []
        for number, photos in enumerate(drawn):
            photos = photos[rng.sample(range(len(photos)), len(photos))]
            if number < CLASS_SIZE:
                gallery.extend(photos[:len(POSES)])
                owners += [number] * len(POSES)
                tries += [(number, photo) for photo in photos[len(POSES):]]
            else:
                tries += [(None, photo) for photo in photos]
        gallery, owners = np.array(gallery), np.array(owners)
        stranger_tries += sum(owner is None for owner, _ in tries)
        own_tries += sum(owner is not None for owner, _ in tries)
        for owner, photo in tries:
            # The limit only decides which score is enough, so one comparison answers for all of them.
            [(found, score)] = match(photo[None], gallery, owners, min(limits), margin)
            for limit, count in counts.items():
                accepted = found is not None and score >= limit
                count["strangers_accepted"] += owner is None and accepted
                count["own_missed"] += owner is not None and not accepted
                count["own_as_someone_else"] += owner is not None and accepted and found != owner
    return ClassTest(stranger_tries, own_tries, [{"limit": limit} | count for limit, count in counts.items()])


def odd_photos(people: list[np.ndarray], limit: float) -> int:
    """Photos that match another person and none of their own. They may be in the wrong folder, but only a person can tell."""
    owners = np.repeat(np.arange(len(people)), [len(photos) for photos in people])
    everyone = np.concatenate(people)
    scores = everyone @ everyone.T
    np.fill_diagonal(scores, -1)
    own = owners[:, None] == owners
    return int((~(own & (scores >= limit)).any(axis=1) & (~own & (scores >= limit)).any(axis=1)).sum())
