from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from academics.models import Course, Department, Subject
from results.models import GradeRule

# Example rules only, not an official university scale: grade, minimum percent, points.
GRADE_RULES = [
    ("A+", 90, 10), ("A", 80, 9), ("B+", 70, 8), ("B", 60, 7), ("C", 50, 6), ("D", 40, 5), ("F", 0, 0),
]

# Subjects per semester: code, name, credits.
COURSES = [
    {
        "department": ("Computer Science and Engineering", "Programming, systems and software."),
        "course": ("B.Tech Computer Science", 4, 8),
        "subjects": {
            1: [("CS101", "Programming in C", 4), ("CS102", "Engineering Mathematics I", 4),
                ("CS103", "Digital Logic", 3), ("CS104", "Communication Skills", 2)],
            2: [("CS201", "Object Oriented Programming", 4), ("CS202", "Engineering Mathematics II", 4),
                ("CS203", "Computer Organisation", 3), ("CS204", "Environmental Studies", 2)],
            3: [("CS301", "Data Structures", 4), ("CS302", "Database Management Systems", 4),
                ("CS303", "Discrete Mathematics", 3), ("CS304", "Operating Systems", 4)],
        },
    },
    {
        "department": ("Commerce", "Accounting, finance and business law."),
        "course": ("B.Com General", 3, 6),
        "subjects": {
            1: [("BC101", "Financial Accounting I", 4), ("BC102", "Business Economics", 4),
                ("BC103", "Business Organisation", 3), ("BC104", "Business English", 2)],
            2: [("BC201", "Financial Accounting II", 4), ("BC202", "Business Law", 4),
                ("BC203", "Banking and Insurance", 3), ("BC204", "Computer Applications", 2)],
            3: [("BC301", "Corporate Accounting", 4), ("BC302", "Business Statistics", 4),
                ("BC303", "Income Tax", 4), ("BC304", "Principles of Marketing", 3)],
        },
    },
    {
        "department": ("Mathematics and Statistics", "Pure mathematics, statistics and data."),
        "course": ("B.Sc Data Science", 3, 6),
        "subjects": {
            1: [("DS101", "Calculus", 4), ("DS102", "Descriptive Statistics", 4),
                ("DS103", "Python Programming", 3), ("DS104", "English for Science", 2)],
            2: [("DS201", "Linear Algebra", 4), ("DS202", "Probability Theory", 4),
                ("DS203", "Data Handling with Pandas", 3), ("DS204", "Environmental Science", 2)],
            3: [("DS301", "Statistical Inference", 4), ("DS302", "Introduction to Databases", 4),
                ("DS303", "Data Visualisation", 3), ("DS304", "Numerical Methods", 3)],
        },
    },
]


class Command(BaseCommand):
    help = "Add made-up demo data. Safe to run again: records that exist are left as they are."

    @transaction.atomic
    def handle(self, *args, **options):
        if not settings.DEMO_MODE:
            raise CommandError("seed_demo only runs when DEMO_MODE=True in .env, so it can't mix with real data.")
        self.seed_grade_rules()
        self.seed_academics()
        self.stdout.write(self.style.SUCCESS("Demo data is ready."))

    def seed_grade_rules(self):
        for grade, min_percent, points in GRADE_RULES:
            GradeRule.objects.get_or_create(
                grade=grade, defaults={"min_percent": min_percent, "grade_points": points}
            )
        self.stdout.write(f"Grade rules: {GradeRule.objects.count()}")

    def seed_academics(self):
        for entry in COURSES:
            name, description = entry["department"]
            department, _ = Department.objects.get_or_create(
                department_name=name, defaults={"description": description}
            )
            course_name, years, semesters = entry["course"]
            course, _ = Course.objects.get_or_create(
                department=department, course_name=course_name,
                defaults={"duration": years, "total_semesters": semesters},
            )
            for semester, subjects in entry["subjects"].items():
                for code, subject_name, credits in subjects:
                    Subject.objects.get_or_create(
                        course=course, subject_code=code,
                        defaults={"semester": semester, "subject_name": subject_name, "credits": credits},
                    )
        self.stdout.write(
            f"Departments: {Department.objects.count()}, courses: {Course.objects.count()}, "
            f"subjects: {Subject.objects.count()}"
        )
