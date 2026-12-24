"""The college rating. Only the latest one of each student counts, so nobody can push it by posting often."""
from collections import Counter
from dataclasses import dataclass

from django.db.models import OuterRef, Subquery

from .models import CollegeFeedback

STARS = range(5, 0, -1)
NEWEST_FIRST = ("-submitted_date", "-pk")


@dataclass(frozen=True)
class RatingSummary:
    counts: dict[int, int]  # students for each number of stars

    @property
    def students(self) -> int:
        return sum(self.counts.values())

    @property
    def average(self) -> float | None:
        """Cut to one decimal, never rounded up. None before the first rating."""
        total = sum(stars * count for stars, count in self.counts.items())
        return (10 * total // self.students) / 10 if self.students else None


def with_latest():
    """Every feedback, with the id of the newest one from the same student as `latest`."""
    newest = CollegeFeedback.objects.filter(student=OuterRef("student")).order_by(*NEWEST_FIRST).values("pk")[:1]
    return CollegeFeedback.objects.annotate(latest=Subquery(newest))


def rating_summary() -> RatingSummary:
    counts = Counter(rating for pk, latest, rating in with_latest().values_list("pk", "latest", "rating") if pk == latest)
    return RatingSummary({stars: counts[stars] for stars in STARS})
