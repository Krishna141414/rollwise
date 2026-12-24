"""A whole college of any size, saved straight into the tables, so 2,000 students take a moment and not minutes."""
import datetime
import random
from decimal import Decimal

from django.utils import timezone

from academics.models import Course, Department, Subject
from accounts.models import User
from attendance.models import Attendance, AttendanceSession
from core.models import AuditLog
from feedback.models import CollegeFeedback
from fees.models import FeeInstallment, FeePayment, FeeStructure, StudentFee
from papers.models import QuestionPaper
from results.models import ExamResult
from students.models import Student

LAST_DAY = datetime.date(2026, 12, 18)
# Amounts with paise that a float can't hold exactly, so adding them up as floats would show.
AMOUNTS = [Decimal("28000.10"), Decimal("41000.35"), Decimal("1850.05")]


def build_college(admin: User, students: int, *, days: int = 4, prefix: str = "R") -> None:
    """Call it again with another prefix to make the college bigger."""
    luck = random.Random(prefix)
    department = Department.objects.create(department_name=f"Science {prefix}")
    Department.objects.create(department_name=f"Closed {prefix}", status="Inactive")
    courses = [
        Course.objects.create(department=department, course_name=name, duration=3, total_semesters=6)
        for name in ("B.Sc Physics", "B.Sc Chemistry", "BCA")
    ]
    subjects = {
        (course.pk, semester): [
            Subject.objects.create(
                course=course, semester=semester, subject_code=f"C{number}{semester}0{position}",
                subject_name=f"Subject {semester}.{position}", credits=Decimal(4), maximum_marks=100, pass_marks=40,
            )
            for position in (1, 2)
        ]
        for number, course in enumerate(courses) for semester in (1, 2, 3)
    }

    users = User.objects.bulk_create(
        User(username=f"{prefix}{number:05}", email=f"{prefix}{number}@example.com".lower(), name=f"Student {number}", password="!",
             is_active=number % 20 != 0)
        for number in range(1, students + 1)
    )
    people = Student.objects.bulk_create(
        Student(
            user=user, roll_number=user.username, department=department, course=courses[number % 3], semester=3,
            section="AB"[number % 2], academic_year="2026-27", admission_year=2025,
            status="Active" if user.is_active else "Inactive",
        )
        for number, user in enumerate(users)
    )

    sessions = [
        AttendanceSession(
            subject=subject, semester=semester, section=section, created_by=admin,
            session_date=LAST_DAY - datetime.timedelta(days=day),
            status="Open" if (day, position, section) == (1, 1, "B") else "Closed", source="Manual",
        )
        for (_, semester), taught in subjects.items() if semester > 1
        for position, subject in enumerate(taught) for section in "AB" for day in range(days)
    ]
    AttendanceSession.objects.bulk_create(sessions)
    classes = {}
    for person in people:
        classes.setdefault((person.course_id, person.section), []).append((person, luck.uniform(0.4, 1)))
    # The classes of semester 2 are older ones, which don't count for students who are in semester 3 now.
    Attendance.objects.bulk_create(
        Attendance(
            session=session, student=person, recognition_method="Manual",
            attendance_status="Present" if luck.random() < chance else "Absent",
        )
        for session in sessions for person, chance in classes.get((session.subject.course_id, session.section), [])
    )

    structures = [
        FeeStructure.objects.create(course=course, academic_year="2026-27", semester=3, fee_type=kind, amount=amount)
        for course in courses for kind, amount in (("Tuition fee", luck.choice(AMOUNTS[:2])), ("Examination fee", AMOUNTS[2]))
    ]
    fees = []
    for person in people:
        for structure in structures:
            if structure.course_id == person.course_id:
                concession = luck.choice([Decimal(0), Decimal(0), Decimal("500.15")])
                fees.append(StudentFee(
                    student=person, fee_structure=structure, total_amount=structure.amount, concession=concession,
                    net_amount=structure.amount - concession,
                    due_date=luck.choice([datetime.date(2026, 12, 1), datetime.date(2027, 2, 28)]),
                ))
    payments, installments = [], []
    for fee in fees:
        share = luck.choice([0, 0, 1, 2, 3])  # nothing, part or all of it
        amounts = {0: [], 1: [Decimal("700.10")], 2: [Decimal("700.10"), Decimal("33.35")], 3: [fee.net_amount]}[share]
        fee.status = {0: "Pending", 3: "Paid"}.get(share, "Partial")
        left = fee.net_amount
        for amount in amounts:
            left -= amount
            payments.append(FeePayment(
                student_fee=fee, amount_paid=amount, payment_date=LAST_DAY - datetime.timedelta(days=luck.randrange(40)),
                payment_mode=luck.choice(["Cash", "UPI", "Bank"]), transaction_reference="REF-1", pending_after=left,
                receipt_number=f"{prefix}2026-{len(payments) + 1:06}", recorded_by=admin,
            ))
        if fee.fee_structure.fee_type == "Tuition fee" and luck.random() < 0.4:
            first = Decimal("600.05")
            for number, amount, due in ((1, first, datetime.date(2026, 11, 30)), (2, fee.net_amount - first, fee.due_date)):
                installments.append(FeeInstallment(student_fee=fee, number=number, amount=amount, due_date=due))
    StudentFee.objects.bulk_create(fees)
    FeePayment.objects.bulk_create(payments)
    FeeInstallment.objects.bulk_create(installments)

    results = []
    for person in people:
        for semester in (1, 2):
            for subject in subjects[person.course_id, semester]:
                internal, external = Decimal(luck.randint(10, 40)), Decimal(luck.randint(10, 60))
                passed = internal + external >= 40
                results.append(ExamResult(
                    student=person, subject=subject, semester=semester, internal_marks=internal, external_marks=external,
                    total_marks=internal + external, grade="B" if passed else "F", grade_points=Decimal(7 if passed else 0),
                    credits_earned=Decimal(4 if passed else 0), result="Pass" if passed else "Fail",
                ))
    ExamResult.objects.bulk_create(results)

    raters = people[::3] + people[::9]  # every ninth student rates twice, and only the later one counts
    CollegeFeedback.objects.bulk_create(CollegeFeedback(student=person, rating=luck.randint(1, 5)) for person in raters)
    QuestionPaper.objects.bulk_create(
        QuestionPaper(
            subject=subjects[courses[0].pk, 3][0], exam_name=f"Test {number}", exam_date=LAST_DAY, duration=60,
            total_marks=20, pattern_json={}, status="Approved" if number < 2 else "Draft", created_by=admin,
            approved_date=timezone.now() if number < 2 else None,
        )
        for number in range(5)
    )
    AuditLog.objects.bulk_create(
        AuditLog(user=admin, action="Payment recorded", target_type="FeePayment", target_id=str(payment.pk),
                 new_value={"receipt": payment.receipt_number, "amount": str(payment.amount_paid), "mode": payment.payment_mode})
        for payment in payments
    )
