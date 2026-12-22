from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models
from django.db.models import Q

from students.models import Student


class CollegeFeedback(models.Model):
    student = models.ForeignKey(Student, on_delete=models.PROTECT, related_name="feedback")
    rating = models.PositiveSmallIntegerField(validators=[MinValueValidator(1), MaxValueValidator(5)])
    feedback_text = models.TextField(blank=True)
    submitted_date = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "college_feedback"
        constraints = [
            models.CheckConstraint(condition=Q(rating__gte=1) & Q(rating__lte=5), name="rating_1_to_5"),
        ]
