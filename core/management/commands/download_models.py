import hashlib
from urllib.error import URLError
from urllib.request import urlopen

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError

# The usual GitHub raw link can return a small Git LFS pointer instead of the model.
BASE_URL = "https://media.githubusercontent.com/media/opencv/opencv_zoo/main/models/"

PIECE = 5 * 1024 * 1024

MODELS = {
    "face_detection_yunet/face_detection_yunet_2023mar.onnx":
        "8f2383e4dd3cfbb4553ea8718107fc0423210dc964f9f4280604804ed2552fa4",
    "face_recognition_sface/face_recognition_sface_2021dec.onnx":
        "0ba9fbfa01b5270c96627c4ef784da859931e02f04419c829e83484087c34e79",
}


class Command(BaseCommand):
    help = "Download the two pretrained face models and check their SHA-256."

    def handle(self, *args, **options):
        folder = settings.PRIVATE_DIR / "models"
        folder.mkdir(parents=True, exist_ok=True)

        for remote_path, expected in MODELS.items():
            path = folder / remote_path.rsplit("/", 1)[-1]
            if not path.exists():
                self.stdout.write(f"Downloading {path.name}")
                partial = path.with_name(path.name + ".part")
                try:
                    with urlopen(BASE_URL + remote_path, timeout=60) as response, partial.open("wb") as file:
                        self.copy(response, file)
                except (URLError, OSError) as error:
                    partial.unlink(missing_ok=True)
                    raise CommandError(f"Could not download {path.name}: {error}. Check the internet and try again.")
                partial.replace(path)

            with path.open("rb") as file:
                actual = hashlib.file_digest(file, "sha256").hexdigest()
            if actual != expected:
                path.unlink()
                raise CommandError(
                    f"{path.name} has the wrong SHA-256 and was deleted. "
                    f"Expected {expected}, got {actual}. Run the command again."
                )
            self.stdout.write(self.style.SUCCESS(f"{path.name}: SHA-256 matches"))

    def copy(self, response, file):
        """Says how far it is, because 37 MB can take minutes and a silent window looks frozen."""
        size = 0
        while piece := response.read(PIECE):
            file.write(piece)
            size += len(piece)
            if len(piece) == PIECE:
                self.stdout.write(f"  {size // (1024 * 1024)} MB so far")
                self.stdout.flush()
