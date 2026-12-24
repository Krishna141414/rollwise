import json
import random
from pathlib import Path

import numpy as np
from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.utils import timezone

from attendance import face_engine
from attendance.accuracy import CLASS_SIZE, PHOTOS_EACH, centre_face, class_test, odd_photos, read_people
from attendance.enrolment import POSES, SAME_PERSON

SPLITS = 30
LIMITS = [SAME_PERSON, 0.4, 0.45, 0.5, 0.55]
SEED = 1  # the same photos give the same result again


class Command(BaseCommand):
    help = (
        f"Try strangers and registered students against a class of {CLASS_SIZE}, {SPLITS} times with other people in it. "
        "Needs a folder with one folder per person, like the AT&T faces. Saves only numbers, never a photo or a name."
    )

    def add_arguments(self, parser):
        parser.add_argument("--data", type=Path, required=True, help="the folder that has one folder per person")
        parser.add_argument("--dataset", required=True, help='what the photos are, such as "AT&T faces". The page shows it')
        parser.add_argument("--output", type=Path, default=settings.BASE_DIR / "docs" / "evaluation" / "class_test.json")

    def handle(self, *args, data, dataset, output, **options):
        if data.resolve().is_relative_to(settings.BASE_DIR):
            raise CommandError("Keep the photos outside the project folder.")
        photos = read_people(data) if data.is_dir() else []
        if not photos:
            raise CommandError(f"{data} needs one folder per person, with at least {PHOTOS_EACH} photos in each.")
        try:
            engine = face_engine.get_engine()
            embeddings = [[centre_face(engine, path) for path in person] for person in photos]
        except (face_engine.FaceModelsMissing, FileNotFoundError) as error:
            raise CommandError(str(error)) from error

        without_face = sum(embedding is None for person in embeddings for embedding in person)
        found = [[embedding for embedding in person if embedding is not None] for person in embeddings]
        people = [np.array(person) for person in found if len(person) > len(POSES)]
        if len(people) < 2 * CLASS_SIZE:
            raise CommandError(
                f"This test needs at least {2 * CLASS_SIZE} people, half of them as strangers. Only {len(people)} can be used."
            )
        limits = sorted({*LIMITS, settings.FACE_MATCH_THRESHOLD})
        result = class_test(people, limits, settings.FACE_MATCH_MARGIN, SPLITS, random.Random(SEED))
        report = {
            "dataset": dataset,
            "models": [face_engine.DETECTOR, face_engine.RECOGNIZER],
            "measured_on": timezone.localdate().isoformat(),
            "people": len(people),
            "photos": sum(map(len, photos)),
            "photos_without_face": without_face,
            "photos_like_someone_else": odd_photos(people, settings.FACE_MATCH_THRESHOLD),
            "class_size": CLASS_SIZE,
            "samples_each": len(POSES),
            "splits": SPLITS,
            "margin": settings.FACE_MATCH_MARGIN,
            "stranger_tries": result.stranger_tries,
            "own_tries": result.own_tries,
            "rates": result.rates,
        }
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")

        self.stdout.write(
            f"{len(people)} people. No face was found in {without_face} of {report['photos']} photos.\n"
            f"Photos that match another person and none of their own: {report['photos_like_someone_else']}.\n"
            f"{result.stranger_tries:,} tries by strangers and {result.own_tries:,} by registered students.\n\n"
            f"{'Limit':>7}{'Strangers accepted':>21}{'Own missed':>13}{'Own as someone else':>22}"
        )
        for row in result.rates:
            self.stdout.write(
                f"{row['limit']:>7}{row['strangers_accepted']:>21}{row['own_missed']:>13}{row['own_as_someone_else']:>22}"
            )
        self.stdout.write(f"\nSaved in {output}")
