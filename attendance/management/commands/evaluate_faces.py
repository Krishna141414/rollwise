import json
from pathlib import Path

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.utils import timezone

from attendance import face_engine
from attendance.accuracy import compare_photos, error_rates
from attendance.enrolment import SAME_PERSON

LIMITS = [number / 100 for number in range(20, 71)]


class Command(BaseCommand):
    help = "Measure wrong and missed matches on the public LFW photo pairs. Saves only numbers, never a photo."

    def add_arguments(self, parser):
        parser.add_argument("--data", type=Path, default=Path.home() / "scikit_learn_data", help="where the photos are kept")
        parser.add_argument("--output", type=Path, default=settings.BASE_DIR / "docs" / "evaluation" / "face_accuracy.json")
        parser.add_argument("--download", action="store_true", help="get the photos first, more than 200 MB")

    def handle(self, *args, data, output, download, **options):
        if data.resolve().is_relative_to(settings.BASE_DIR):
            raise CommandError("Keep the photos outside the project folder.")
        folder = data / "lfw_home"
        if download:
            self.download(data)
        if not (folder / "pairs.txt").exists() or not (folder / "lfw_funneled").exists():
            raise CommandError("The LFW photos are not here yet. Run evaluate_faces --download (more than 200 MB).")
        try:
            engine = face_engine.get_engine()
            result = compare_photos(folder, engine)
        except (face_engine.FaceModelsMissing, FileNotFoundError) as error:
            raise CommandError(str(error)) from error

        ours, opencv = (self.rates(result, limit) for limit in (settings.FACE_MATCH_THRESHOLD, SAME_PERSON))
        report = {
            "dataset": "Labeled Faces in the Wild, funneled photos, the 10-fold pairs",
            "models": [face_engine.DETECTOR, face_engine.RECOGNIZER],
            "measured_on": timezone.localdate().isoformat(),
            "photos": result.photos,
            "photos_without_face": result.without_face,
            "same_pairs": len(result.same),
            "different_pairs": len(result.different),
            "pairs_left_out": result.left_out,
            "at_our_limit": ours,
            "at_opencv_limit": opencv,
            "rates": [self.rates(result, limit) for limit in LIMITS],
        }
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")

        self.stdout.write(
            f"{len(result.same)} pairs of the same person and {len(result.different)} pairs of different people.\n"
            f"No face was found in {result.without_face} of {result.photos} photos, "
            f"so {result.left_out} pairs were left out.\n\n"
            f"{'Limit':>7}{'Wrong matches':>16}{'Missed matches':>17}"
        )
        for row in [*report["rates"][::5], None, opencv, ours]:
            self.stdout.write(
                f"{row['limit']:>7}{self.percent(row['wrong_match']):>16}{self.percent(row['missed_match']):>17}"
                if row else "\nOpenCV's limit, then ours:"
            )
        self.stdout.write(f"\nSaved in {output}")

    def rates(self, result, limit):
        wrong, missed = error_rates(result.same, result.different, limit)
        return {"limit": limit, "wrong_match": wrong, "missed_match": missed}

    def percent(self, rate):
        return "–" if rate is None else f"{rate:.2f}%"

    def download(self, data):
        try:
            from sklearn.datasets import fetch_lfw_pairs
        except ImportError as error:
            raise CommandError("Run pip install -r requirements-dev.txt first.") from error
        try:
            # Only for the download. Loading every full-size photo this way would need several GB of memory.
            fetch_lfw_pairs(subset="test", data_home=data, n_retries=1)
        except OSError as error:
            raise CommandError(f"The photos could not be downloaded: {error}") from error
