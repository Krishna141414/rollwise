from django.conf import settings
from django.core.validators import MinValueValidator
from django.db import models
from django.db.models import F, Q

from academics.models import Course
from students.models import Student


class FeeStructure(models.Model):
    course = models.ForeignKey(Course, on_delete=models.PROTECT, related_name="fee_structures")
    academic_year = models.CharField(max_length=9)
    semester = models.PositiveSmallIntegerField(validators=[MinValueValidator(1)])
    fee_type = models.CharField(max_length=50)
    amount = models.DecimalField(max_digits=10, decimal_places=2)

    class Meta:
        db_table = "fee_structures"
        constraints = [
            models.UniqueConstraint(
                fields=["course", "academic_year", "semester", "fee_type"], name="fee_structure_unique"
            ),
            models.CheckConstraint(condition=Q(amount__gt=0), name="fee_structure_amount_above_zero"),
        ]

    def __str__(self):
        return f"{self.fee_type}, {self.course} semester {self.semester}, {self.academic_year}"


class StudentFee(models.Model):
    class PaymentStatus(models.TextChoices):
        PENDING = "Pending"
        PARTIAL = "Partial"
        PAID = "Paid"

    student = models.ForeignKey(Student, on_delete=models.PROTECT, related_name="fees")
    fee_structure = models.ForeignKey(FeeStructure, on_delete=models.PROTECT, related_name="student_fees")
    total_amount = models.DecimalField(max_digits=10, decimal_places=2)
    concession = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    net_amount = models.DecimalField(max_digits=10, decimal_places=2)
    due_date = models.DateField()
    status = models.CharField(max_length=10, choices=PaymentStatus, default=PaymentStatus.PENDING)

    class Meta:
        db_table = "student_fees"
        constraints = [
            models.UniqueConstraint(fields=["student", "fee_structure"], name="fee_assigned_once_per_student"),
            models.CheckConstraint(
                condition=Q(concession__gte=0) & Q(concession__lte=F("total_amount")),
                name="concession_within_total",
            ),
        ]


class FeePayment(models.Model):
    class Mode(models.TextChoices):
        CASH = "Cash"
        UPI = "UPI", "UPI"
        BANK = "Bank"

    student_fee = models.ForeignKey(StudentFee, on_delete=models.PROTECT, related_name="payments")
    amount_paid = models.DecimalField(max_digits=10, decimal_places=2)
    payment_date = models.DateField(db_index=True)
    payment_mode = models.CharField(max_length=10, choices=Mode)
    transaction_reference = models.CharField(max_length=100, blank=True)
    receipt_number = models.CharField(max_length=30, unique=True)
    # Kept as they were when the money came in, so a receipt printed again later says the same.
    pending_after = models.DecimalField(max_digits=10, decimal_places=2)
    installment_note = models.TextField(blank=True)
    recorded_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")

    class Meta:
        db_table = "fee_payments"
        constraints = [
            models.CheckConstraint(condition=Q(amount_paid__gt=0), name="payment_above_zero"),
            models.CheckConstraint(
                condition=Q(payment_mode="Cash") | ~Q(transaction_reference=""),
                name="reference_needed_for_upi_and_bank",
                violation_error_message="Enter the transaction reference for a UPI or bank payment.",
            ),
        ]

    def __str__(self):
        return self.receipt_number


class FeeInstallment(models.Model):
    student_fee = models.ForeignKey(StudentFee, on_delete=models.PROTECT, related_name="installments")
    number = models.PositiveSmallIntegerField()
    amount = models.DecimalField(max_digits=10, decimal_places=2)
    due_date = models.DateField()

    class Meta:
        db_table = "fee_installments"
        ordering = ["number"]
        constraints = [
            models.UniqueConstraint(fields=["student_fee", "number"], name="installment_number_unique"),
            models.CheckConstraint(condition=Q(amount__gt=0), name="installment_above_zero"),
        ]
