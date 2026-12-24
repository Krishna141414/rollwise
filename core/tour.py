"""The guided tour of demo mode: which page, what it points at, and what it says. static/js/tour.js plays it."""
from dataclasses import dataclass

from django.conf import settings
from django.urls import reverse

from accounts.models import User


@dataclass
class TourStep:
    url_name: str
    selector: str  # a step is skipped when the page doesn't have it
    title: str
    text: str


# Never a page with the camera on it. Steps on the same page follow each other.
STEPS = [
    TourStep(
        "admin_dashboard", ".bento > :nth-child(1)", "The day at a glance",
        "The dashboard opens with the last day that had classes: how many students were present, and how that compares with the days before.",
    ),
    TourStep(
        "admin_dashboard", ".bento > :nth-child(2)", "Fees without a calculator",
        "What has been paid, what is still open and what is late. It also shows how much came by cash, UPI and bank.",
    ),
    TourStep(
        "student_list", ".table-frame", "Every student in one list",
        "Search and filter here, add one student by hand, or upload a whole class from Excel.",
    ),
    TourStep(
        "academics", ".table-frame", "Departments, courses and subjects",
        "Everything else hangs on these. A subject belongs to a course and a semester, so each class list is always right.",
    ),
    TourStep(
        "attendance", ".table-frame", "Attendance by face",
        "Each row is one class. The camera marks students as they look at it, and the Admin can correct any mark with a reason.",
    ),
    TourStep(
        "face_list", ".table-frame", "Consent comes first",
        "A face is registered only after the student agrees. Only encrypted numbers are saved, and they are deleted when the student changes their mind.",
    ),
    TourStep(
        "attendance_low", ".table-frame", "Who needs help",
        "Students below the attendance limit, with the number of classes each one still has to attend to get back above it.",
    ),
    TourStep(
        "fees", ".table-frame", "Fees for each student",
        "Concessions, instalments and a receipt for every payment. The balance and the status are worked out from the payments.",
    ),
    TourStep(
        "question_bank", ".table-frame", "The question bank",
        "Each question has a unit, marks, a difficulty, a course outcome and a Bloom's level. Question papers are made from these.",
    ),
    TourStep(
        "question_map", ".coverage", "Gaps are easy to spot",
        "The map counts the questions for each unit and difficulty. An empty cell shows where the bank needs more.",
    ),
    TourStep(
        "paper_list", ".table-frame, .empty-state", "Question papers by rules",
        "Choose the sections, units and difficulty, and a paper is drawn at random inside those rules. No AI writes the questions.",
    ),
    TourStep(
        "results", ".table-frame", "Exam results",
        "Marks are uploaded from Excel. The grade, the grade points and the credits follow from the college's own grade rules.",
    ),
    TourStep(
        "feedback", ".rating", "What students think",
        "Students rate the college and can leave a comment. The average uses the latest feedback of each student.",
    ),
    TourStep(
        "reports", ".report-head", "Reports to download",
        "Attendance, fee collection, pending fees and exam results. Filter any of them, then download it as Excel or PDF.",
    ),
    TourStep(
        "audit_log", ".table-frame", "Who changed what",
        "Payments, corrected marks and other important changes are listed with the person and the time. Nobody can edit this list.",
    ),
    TourStep(
        "how_it_works", ".walk-show", "See how it works",
        "Two animations go through face attendance and question papers step by step. Play them at your own speed after the tour.",
    ),
    TourStep(
        "how_it_works_accuracy", ".accuracy-pairs", "How often it is wrong",
        "The measured results of the face matching, with its limits. That is the last stop. Close the tour and look around.",
    ),
]


def tour_steps() -> list[dict]:
    return [
        {"url": reverse(step.url_name), "selector": step.selector, "title": step.title, "text": step.text} for step in STEPS
    ]


def tour(request):
    """For the templates. Without it, a page has no button, no steps and no script of the tour."""
    user = getattr(request, "user", None)
    if not settings.DEMO_MODE or user is None or not user.is_authenticated or user.user_type != User.Type.ADMIN:
        return {}
    return {"tour_steps": tour_steps()}
