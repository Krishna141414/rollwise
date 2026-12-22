from django.core.exceptions import ValidationError
from django.core.validators import MinValueValidator
from django.db import models
from django.db.models import F, Q

from core.models import Status


class Department(models.Model):
    department_name = models.CharField(max_length=100, unique=True)
    description = models.TextField(blank=True)
    status = models.CharField(max_length=10, choices=Status, default=Status.ACTIVE)

    class Meta:
        db_table = "departments"

    def __str__(self):
        return self.department_name


class Course(models.Model):
    department = models.ForeignKey(Department, on_delete=models.PROTECT, related_name="courses")
    course_name = models.CharField(max_length=100)
    duration = models.PositiveSmallIntegerField("duration in years", validators=[MinValueValidator(1)])
    total_semesters = models.PositiveSmallIntegerField(validators=[MinValueValidator(1)])
    status = models.CharField(max_length=10, choices=Status, default=Status.ACTIVE)

    class Meta:
        db_table = "courses"
        constraints = [
            models.UniqueConstraint(fields=["department", "course_name"], name="course_unique_in_department"),
        ]

    def __str__(self):
        return self.course_name

    def semester_problem(self, semester: int) -> str:
        if semester > self.total_semesters:
            return f"{self} has only {self.total_semesters} semesters."
        return ""


class Subject(models.Model):
    course = models.ForeignKey(Course, on_delete=models.PROTECT, related_name="subjects")
    semester = models.PositiveSmallIntegerField(validators=[MinValueValidator(1)])
    subject_code = models.CharField(max_length=20)
    subject_name = models.CharField(max_length=100)
    credits = models.DecimalField(max_digits=3, decimal_places=1, validators=[MinValueValidator(0)])
    maximum_marks = models.PositiveSmallIntegerField(default=100, validators=[MinValueValidator(1)])
    pass_marks = models.PositiveSmallIntegerField(default=40)
    status = models.CharField(max_length=10, choices=Status, default=Status.ACTIVE)

    class Meta:
        db_table = "subjects"
        constraints = [
            models.UniqueConstraint(fields=["course", "subject_code"], name="subject_code_unique_in_course"),
            models.CheckConstraint(
                condition=Q(pass_marks__lte=F("maximum_marks")),
                name="subject_pass_marks_within_maximum",
                violation_error_message="Pass marks cannot be more than the maximum marks.",
            ),
            models.CheckConstraint(condition=Q(semester__gte=1), name="subject_semester_from_1"),
        ]

    def __str__(self):
        return f"{self.subject_code} {self.subject_name}"

    def clean(self):
        check_semester(self)


def check_semester(record):
    """A database constraint cannot look into the courses table, so this runs in full_clean()."""
    if record.course_id and record.semester:
        problem = record.course.semester_problem(record.semester)
        if problem:
            raise ValidationError({"semester": problem})
