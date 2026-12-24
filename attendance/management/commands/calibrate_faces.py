from itertools import combinations

import numpy as np
from django.conf import settings
from django.core.management.base import BaseCommand

from attendance.enrolment import POSES
from attendance.gallery import read_faces, usable_faces


class Command(BaseCommand):
    help = "Compare the registered faces with each other, to choose FACE_MATCH_THRESHOLD from real scores."

    def handle(self, *args, **options):
        gallery = read_faces(list(usable_faces()))
        if gallery.unreadable:
            faces = "1 face" if gallery.unreadable == 1 else f"{gallery.unreadable} faces"
            self.stdout.write(f"{faces} could not be read. Those students have to register again.")
        if not gallery.owner_ids:
            self.stdout.write("No registered faces to compare. Register some first.")
            return

        straight, turned, different = self.compare(gallery)
        students = len(set(gallery.owner_ids))
        self.stdout.write(f"{students} student{'' if students == 1 else 's'}, {len(gallery.owner_ids)} samples.\n\n")
        self.stdout.write(f"{'':<30}{'Pairs':>7}{'Lowest':>9}{'Middle':>9}{'Highest':>9}")
        self.write_row("Same person, looking straight", straight)
        self.write_row("Same person, head turned", turned)
        self.write_row("Different people", different)

        limit = settings.FACE_MATCH_THRESHOLD
        below = sum(score < limit for score in straight)
        reaching = sum(score >= limit for score in different)
        self.stdout.write(f"\nFACE_MATCH_THRESHOLD is {limit:.3g}:")
        self.stdout.write(f"  {below} of {len(straight)} pairs of the same person are below it, looking straight (missed)")
        if different:
            self.stdout.write(f"  {reaching} of {len(different)} pairs of different people reach it (wrong match)")
        else:
            self.stdout.write("  Different people can be compared once at least two students are registered.")
        self.stdout.write(
            "\nThe samples of one student were taken within a minute, so the same-person scores are better here "
            "than on another day. Try a new limit with the camera before you keep it."
        )

    def compare(self, gallery):
        """Each pair of samples once."""
        scores = gallery.embeddings @ gallery.embeddings.T
        straight, turned, different = [], [], []
        for one, two in combinations(range(len(gallery.owner_ids)), 2):
            if gallery.owner_ids[one] != gallery.owner_ids[two]:
                pairs = different
            elif POSES[one % len(POSES)] == POSES[two % len(POSES)] == "front":
                pairs = straight
            else:
                pairs = turned
            pairs.append(float(scores[one, two]))
        return straight, turned, different

    def write_row(self, name, scores):
        numbers = [min(scores), float(np.median(scores)), max(scores)] if scores else []
        self.stdout.write(f"{name:<30}{len(scores):>7}" + "".join(f"{number:>9.3f}" for number in numbers))
