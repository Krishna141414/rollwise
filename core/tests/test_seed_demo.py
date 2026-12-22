import pytest
from django.core.management import CommandError, call_command

from academics.models import Course, Department, Subject
from results.models import GradeRule

pytestmark = pytest.mark.django_db


def test_refuses_outside_demo_mode(settings):
    settings.DEMO_MODE = False
    with pytest.raises(CommandError, match="DEMO_MODE"):
        call_command("seed_demo")
    assert not Department.objects.exists()


def test_running_twice_adds_nothing_and_keeps_edits(settings):
    settings.DEMO_MODE = True
    call_command("seed_demo")
    counts = [model.objects.count() for model in (GradeRule, Department, Course, Subject)]
    GradeRule.objects.filter(grade="A").update(min_percent=82)

    call_command("seed_demo")

    assert [model.objects.count() for model in (GradeRule, Department, Course, Subject)] == counts
    assert counts[0] == 7 and counts[2] == 3
    assert GradeRule.objects.get(grade="A").min_percent == 82
    for record in (*Course.objects.all(), *Subject.objects.select_related("course")):
        record.full_clean()
