from decimal import Decimal

import pytest

from academics.models import Subject
from core.management.commands.seed_demo import GRADE_RULES
from results.models import GradeRule
from results.services import save_results


@pytest.fixture(autouse=True)
def private_folder(settings, tmp_path):
    settings.PRIVATE_DIR = tmp_path


@pytest.fixture
def rules(db):
    return GradeRule.objects.bulk_create(
        GradeRule(grade=grade, min_percent=Decimal(percent), grade_points=Decimal(points))
        for grade, percent, points in GRADE_RULES
    )


@pytest.fixture
def add_subject(course):
    def add(code, **changes):
        details = {"semester": 3, "subject_name": f"Subject {code}", "credits": Decimal("4")}
        return Subject.objects.create(course=course, subject_code=code, **details | changes)

    return add


@pytest.fixture
def give(rules, admin):
    """Saves one result, the way an upload does."""

    def give(student, subject, internal, external):
        save_results([(student, subject, Decimal(internal), Decimal(external))], by=admin)
        return student.results.get(subject=subject)

    return give
