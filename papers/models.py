from django.conf import settings
from django.core.validators import MinValueValidator
from django.db import models

from academics.models import Subject
from core.models import Status


class Question(models.Model):
    class Type(models.TextChoices):
        SHORT = "Short"
        LONG = "Long"

    class Difficulty(models.TextChoices):
        EASY = "Easy"
        MEDIUM = "Medium"
        HARD = "Hard"

    class CourseOutcome(models.TextChoices):
        CO1 = "CO1", "CO1"
        CO2 = "CO2", "CO2"
        CO3 = "CO3", "CO3"
        CO4 = "CO4", "CO4"
        CO5 = "CO5", "CO5"
        CO6 = "CO6", "CO6"

    class BloomLevel(models.IntegerChoices):
        REMEMBER = 1
        UNDERSTAND = 2
        APPLY = 3
        ANALYSE = 4
        EVALUATE = 5
        CREATE = 6

    subject = models.ForeignKey(Subject, on_delete=models.PROTECT, related_name="questions")
    unit_number = models.PositiveSmallIntegerField(validators=[MinValueValidator(1)])
    question_text = models.TextField()
    question_type = models.CharField(max_length=10, choices=Type)
    difficulty = models.CharField(max_length=10, choices=Difficulty)
    marks = models.PositiveSmallIntegerField(validators=[MinValueValidator(1)])
    status = models.CharField(max_length=10, choices=Status, default=Status.ACTIVE)
    course_outcome = models.CharField(max_length=3, choices=CourseOutcome, blank=True)
    bloom_level = models.PositiveSmallIntegerField("Bloom's level", choices=BloomLevel, null=True, blank=True)

    class Meta:
        db_table = "question_bank"
        indexes = [
            models.Index(fields=["subject", "unit_number", "question_type", "marks"], name="question_filter_idx"),
        ]

    def __str__(self):
        return self.question_text[:80]


class QuestionPaper(models.Model):
    class State(models.TextChoices):
        DRAFT = "Draft"
        APPROVED = "Approved"

    subject = models.ForeignKey(Subject, on_delete=models.PROTECT, related_name="question_papers")
    exam_name = models.CharField(max_length=150)
    exam_date = models.DateField()
    duration = models.PositiveSmallIntegerField("duration in minutes", validators=[MinValueValidator(1)])
    total_marks = models.PositiveSmallIntegerField(validators=[MinValueValidator(1)])
    pattern_json = models.JSONField()
    generated_file = models.CharField(max_length=255, blank=True)
    status = models.CharField(max_length=10, choices=State, default=State.DRAFT)
    created_date = models.DateTimeField(auto_now_add=True)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    approved_date = models.DateTimeField(null=True, blank=True)
    # The whole paper as it was approved. The page and the PDF read this, so later edits can't reach them.
    approved_copy = models.JSONField(null=True, blank=True)

    class Meta:
        db_table = "question_papers"

    def __str__(self):
        return f"{self.exam_name}, {self.subject}"


class QuestionPaperItem(models.Model):
    question_paper = models.ForeignKey(QuestionPaper, on_delete=models.PROTECT, related_name="items")
    question = models.ForeignKey(Question, on_delete=models.PROTECT, related_name="paper_items")
    question_order = models.PositiveSmallIntegerField()
    section_name = models.CharField(max_length=20)

    class Meta:
        db_table = "question_paper_items"
        ordering = ["question_order"]
        constraints = [
            models.UniqueConstraint(fields=["question_paper", "question"], name="question_once_per_paper"),
            models.UniqueConstraint(fields=["question_paper", "question_order"], name="order_once_per_paper"),
        ]
