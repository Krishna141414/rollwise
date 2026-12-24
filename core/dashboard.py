"""The numbers of both dashboards. Every rule comes from the service of its own app."""
from django.db.models import Count, Q
from django.utils import timezone

from academics.models import Course, Department
from attendance.summaries import last_day_with_sessions, low_attendance, overall_tally, recent_days, summarise_day
from feedback.services import rating_summary
from fees.models import FeePayment, StudentFee
from fees.services import add_up, every_account, fees_of_student, paid_by_mode
from papers.models import Question, QuestionPaper
from results.services import by_semester, outcomes_by_semester, results_of
from students.models import Student

from .models import Status

DAYS_IN_CHART = 10
LOW_NAMES = 5


def office_numbers() -> dict:
    today = timezone.localdate()
    last_day = last_day_with_sessions(today)
    fees, low = every_account(StudentFee.objects.all()), low_attendance()
    days, outcomes = recent_days(today, DAYS_IN_CHART), outcomes_by_semester()
    return {
        **Student.objects.aggregate(
            students=Count("pk", filter=Q(status=Status.ACTIVE)),
            inactive_students=Count("pk", filter=~Q(status=Status.ACTIVE)),
        ),
        "departments": Department.objects.filter(status=Status.ACTIVE).count(),
        "courses": Course.objects.filter(status=Status.ACTIVE).count(),
        "day": summarise_day(last_day) if last_day else None,
        "days": days,
        "lowest_day": min(days, key=lambda row: row.tally.percent, default=None),
        "highest_day": max(days, key=lambda row: row.tally.percent, default=None),
        "low": low[:LOW_NAMES],
        "low_count": len(low),
        "has_fees": bool(fees),
        "fees": add_up(fees),
        "paid_by": paid_by_mode(FeePayment.objects.only("payment_mode", "amount_paid")),
        "outcomes": outcomes,
        "passed": sum(row["passed"] for row in outcomes),
        "failed": sum(row["failed"] for row in outcomes),
        "rating": rating_summary(),
        "questions": Question.objects.filter(status=Status.ACTIVE).count(),
        **QuestionPaper.objects.aggregate(
            papers=Count("pk"),
            approved_papers=Count("pk", filter=Q(status=QuestionPaper.State.APPROVED)),
            draft_papers=Count("pk", filter=Q(status=QuestionPaper.State.DRAFT)),
        ),
    }


def student_numbers(student: Student) -> dict:
    fees, semesters = fees_of_student(student), by_semester(results_of(student))
    return {
        "overall": overall_tally(student),
        "has_fees": bool(fees),
        "fees": add_up(fees),
        "latest": semesters[0] if semesters else None,
        "semesters": semesters[:1],  # the template for the table takes a list
    }
