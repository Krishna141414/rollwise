from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models
from django.db.models import Q

from academics.models import Subject
from core.models import Status
from students.models import Student


class GradeRule(models.Model):
    grade = models.CharField(max_length=5, unique=True)
    min_percent = models.DecimalField(
        max_digits=5, decimal_places=2, validators=[MinValueValidator(0), MaxValueValidator(100)]
    )
    grade_points = models.DecimalField(max_digits=4, decimal_places=2, validators=[MinValueValidator(0)])
    status = models.CharField(max_length=10, choices=Status, default=Status.ACTIVE)

    class Meta:
        db_table = "grade_rules"
        ordering = ["-min_percent"]

    def __str__(self):
        return self.grade


class ExamResult(models.Model):
    class Outcome(models.TextChoices):
        PASS = "Pass"
        FAIL = "Fail"

    student = models.ForeignKey(Student, on_delete=models.PROTECT, related_name="results")
    subject = models.ForeignKey(Subject, on_delete=models.PROTECT, related_name="results")
    semester = models.PositiveSmallIntegerField(validators=[MinValueValidator(1)])
    internal_marks = models.DecimalField(max_digits=6, decimal_places=2)
    external_marks = models.DecimalField(max_digits=6, decimal_places=2)
    total_marks = models.DecimalField(max_digits=6, decimal_places=2)
    grade = models.CharField(max_length=5)
    grade_points = models.DecimalField(max_digits=4, decimal_places=2)
    credits_earned = models.DecimalField(max_digits=3, decimal_places=1)
    result = models.CharField(max_length=10, choices=Outcome)

    class Meta:
        db_table = "exam_results"
        constraints = [
            models.UniqueConstraint(fields=["student", "subject"], name="one_result_per_student_and_subject"),
            models.CheckConstraint(
                condition=Q(internal_marks__gte=0) & Q(external_marks__gte=0), name="marks_not_negative"
            ),
        ]
