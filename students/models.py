from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import MinValueValidator
from django.db import models

from academics.models import Course, Department, check_semester
from core.models import Status


class Student(models.Model):
    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="student")
    roll_number = models.CharField(max_length=30, unique=True)
    department = models.ForeignKey(Department, on_delete=models.PROTECT, related_name="students")
    course = models.ForeignKey(Course, on_delete=models.PROTECT, related_name="students")
    semester = models.PositiveSmallIntegerField(validators=[MinValueValidator(1)])
    section = models.CharField(max_length=10)
    academic_year = models.CharField(max_length=9)
    admission_year = models.PositiveSmallIntegerField()
    status = models.CharField(max_length=10, choices=Status, default=Status.ACTIVE)

    class Meta:
        db_table = "students"
        indexes = [models.Index(fields=["course", "semester", "section"], name="student_class_idx")]

    def __str__(self):
        return f"{self.roll_number} {self.user.name}"

    def clean(self):
        if self.course_id and self.department_id and self.course.department_id != self.department_id:
            raise ValidationError({"department": f"{self.course} does not belong to this department."})
        check_semester(self)
