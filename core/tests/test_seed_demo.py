import re

import pytest
from django.core.management import CommandError, call_command
from django.db.models import Count

from academics.models import Course, Department, Subject
from results.models import GradeRule
from students.models import Student

pytestmark = pytest.mark.django_db

MODELS = (GradeRule, Department, Course, Subject, Student)


def test_refuses_outside_demo_mode(settings):
    settings.DEMO_MODE = False
    with pytest.raises(CommandError, match="DEMO_MODE"):
        call_command("seed_demo")
    assert not Department.objects.exists()


def test_running_twice_adds_nothing_and_keeps_edits(settings):
    settings.DEMO_MODE = True
    call_command("seed_demo")
    counts = [model.objects.count() for model in MODELS]
    GradeRule.objects.filter(grade="A").update(min_percent=82)

    call_command("seed_demo")

    assert [model.objects.count() for model in MODELS] == counts
    assert counts[0] == 7 and counts[2] == 3
    assert GradeRule.objects.get(grade="A").min_percent == 82
    for record in (*Course.objects.all(), *Subject.objects.select_related("course")):
        record.full_clean()


def test_adds_60_made_up_students_in_3_courses(settings, capsys):
    settings.DEMO_MODE = True
    call_command("seed_demo")
    students = Student.objects.select_related("user", "course", "department")
    assert len(students) == 60
    assert sorted(students.values_list("course").annotate(Count("pk")).values_list("pk__count", flat=True)) == [20] * 3
    assert len({student.user.name for student in students}) == 60
    for student in students:
        student.full_clean()
        assert student.user.email.endswith("@example.com") and student.user.must_change_password

    logins = re.findall(r"^  (\S+)  (\S+)$", capsys.readouterr().out, re.MULTILINE)
    assert len(logins) == 3
    for roll_number, password in logins:
        assert Student.objects.get(roll_number=roll_number).user.check_password(password)
    call_command("seed_demo")
    assert not re.findall(r"^  (\S+)  (\S+)$", capsys.readouterr().out, re.MULTILINE)
