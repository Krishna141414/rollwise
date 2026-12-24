import datetime
import random
from decimal import Decimal

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from academics.models import Course, Department, Subject
from accounts.models import User
from attendance.models import Attendance, AttendanceSession
from core.models import Status
from core.money import PAISA
from feedback.demo_feedback import DEMO_FEEDBACK, EARLIER_FEEDBACK
from feedback.models import CollegeFeedback
from fees.models import FeeStructure, StudentFee
from fees.services import assign_fee, record_payment, set_terms
from papers.demo_questions import DEMO_QUESTIONS
from papers.models import Question
from results.models import ExamResult, GradeRule
from results.services import ResultError, save_results
from students.models import Student
from students.services import create_student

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

# Classes in each course: semester, section, admission year, number of students.
ACADEMIC_YEAR = "2026-27"
CLASSES = [(3, "A", 2025, 8), (3, "B", 2025, 6), (1, "A", 2026, 6)]

# Each course uses three surnames of its own, so no two students share a full name.
FIRST_NAMES = [
    "Aarav", "Ananya", "Bhavesh", "Charu", "Deepak", "Esha", "Farhan", "Gauri", "Harish", "Isha",
    "Jatin", "Kavya", "Lokesh", "Meera", "Nikhil", "Pooja", "Rahul", "Sneha", "Tarun", "Zoya",
]
SURNAMES = ["Rao", "Sharma", "Nair", "Khan", "Patil", "Das", "Reddy", "Joshi", "Menon"]

# Six weeks of classes. The dates are fixed, so running this on another day adds nothing new.
FIRST_DAY = datetime.date(2026, 11, 9)
WEEKS = 6
# Which two of the four subjects meet, Monday to Friday, and when.
TIMETABLE = [(0, 1), (2, 3), (0, 2), (1, 3), (1, 0)]
START_TIMES = [datetime.time(9, 30), datetime.time(11, 30)]
# How likely each student is to come. They take turns, so every class has somebody with low attendance.
ATTENDANCE_CHANCES = [0.97, 0.88, 0.93, 0.62, 0.84]

# Tuition for one semester of each course, in the order of COURSES.
TUITION = [Decimal("62500.00"), Decimal("28000.00"), Decimal("41000.00")]
EXAM_FEE = Decimal("1850.00")
PASSED, COMING = datetime.date(2026, 12, 15), datetime.date(2027, 2, 28)
# Fees are written as percentages, so they fit each course. A plan has the concession and its reason, the due date or
# the instalments, and the payments with their dates. Students take turns, so every class has fees in every state.
IN_THREE = [(40, datetime.date(2026, 11, 30)), (30, datetime.date(2027, 1, 31)), (30, COMING)]
TUITION_PLANS = [
    {"due": PASSED, "payments": [(100, datetime.date(2026, 11, 12))]},
    {"due": PASSED, "payments": [(40, datetime.date(2026, 12, 3))]},
    {"due": PASSED, "payments": []},
    {"parts": IN_THREE, "payments": [(40, datetime.date(2026, 11, 26)), (10, datetime.date(2026, 12, 18))]},
    {"concession": 20, "reason": "Merit", "parts": IN_THREE, "payments": [(25, datetime.date(2026, 11, 28))]},
    {"concession": 25, "reason": "Sports quota", "due": PASSED,
     "payments": [(60, datetime.date(2026, 11, 17)), (40, datetime.date(2026, 12, 9))]},
    {"due": COMING, "payments": []},
    {"parts": IN_THREE, "payments": [(40, datetime.date(2026, 11, 20)), (60, datetime.date(2026, 12, 11))]},
]
EXAM_PLANS = [
    {"due": COMING, "payments": [(100, datetime.date(2026, 12, 16))]},
    {"due": COMING, "payments": []},
    {"due": COMING, "payments": []},
]

# The usual share of the marks for each student. They take turns, so every class has good marks and some fails.
MARK_LEVELS = [0.92, 0.68, 0.79, 0.41, 0.61, 0.85, 0.73]
INTERNAL_SHARE = Decimal("0.4")
LAST_FEEDBACK = datetime.datetime(2026, 12, 22, 16, 0, tzinfo=datetime.UTC)


class Command(BaseCommand):
    help = "Add made-up demo data. Safe to run again: records that exist are left as they are."

    @transaction.atomic
    def handle(self, *args, **options):
        if not settings.DEMO_MODE:
            raise CommandError("seed_demo only runs when DEMO_MODE=True in .env, so it can't mix with real data.")
        self.seed_grade_rules()
        self.seed_academics()
        self.seed_students()
        self.seed_attendance()
        self.seed_fees()
        self.seed_questions()
        self.seed_results()
        self.seed_feedback()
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

    def seed_students(self):
        logins = []
        self.chances = {}
        for course_number, entry in enumerate(COURSES):
            course = Course.objects.get(
                department__department_name=entry["department"][0], course_name=entry["course"][0]
            )
            code = entry["subjects"][1][0][0][:2]  # CS from CS101
            position = 0
            for semester, section, admission_year, size in CLASSES:
                for _ in range(size):
                    first_name = FIRST_NAMES[position]
                    surname = SURNAMES[course_number * 3 + position % 3]
                    position += 1
                    roll_number = f"{code}{admission_year % 100}{position:03}"
                    self.chances[roll_number] = ATTENDANCE_CHANCES[position % len(ATTENDANCE_CHANCES)]
                    if Student.objects.filter(roll_number=roll_number).exists():
                        continue
                    _, password = create_student(
                        roll_number=roll_number,
                        name=f"{first_name} {surname}",
                        email=f"{roll_number.lower()}@example.com",
                        course=course,
                        semester=semester,
                        section=section,
                        academic_year=ACADEMIC_YEAR,
                        admission_year=admission_year,
                    )
                    if position == 1:
                        logins.append((roll_number, password))
        self.stdout.write(f"Students: {Student.objects.count()}")
        if logins:
            self.stdout.write("One student login for each course. The passwords are not shown again:")
            for roll_number, password in logins:
                self.stdout.write(f"  {roll_number}  {password}")

    def first_admin(self):
        return User.objects.filter(user_type=User.Type.ADMIN, is_active=True).order_by("pk").first()

    def seed_attendance(self):
        admin = self.first_admin()
        if not admin:
            self.stdout.write("Attendance: skipped, because a session needs an Admin. Run createsuperuser, then this again.")
            return
        sessions = [
            session
            for entry in COURSES
            for semester, section, *_ in CLASSES
            for session in self.missing_sessions(entry, semester, section, admin)
        ]
        AttendanceSession.objects.bulk_create(sessions)

        classes = {}
        for student in Student.objects.filter(roll_number__in=self.chances, status=Status.ACTIVE):
            classes.setdefault((student.course_id, student.semester, student.section), []).append(student)
        Attendance.objects.bulk_create(
            Attendance(
                session=session, student=student, attendance_status=self.demo_mark(session, student),
                recognition_method=Attendance.Method.MANUAL,
            )
            for session in sessions
            for student in classes.get((session.subject.course_id, session.semester, session.section), [])
        )
        self.stdout.write(f"Attendance sessions: {AttendanceSession.objects.count()}, {len(sessions)} of them new")

    def missing_sessions(self, entry, semester, section, admin):
        """The demo classes of one section, without the days on which the subject already has a session."""
        codes = [code for code, *_ in entry["subjects"][semester]]
        subjects = {
            subject.subject_code: subject
            for subject in Subject.objects.filter(course__course_name=entry["course"][0], subject_code__in=codes)
        }
        taken = set(
            AttendanceSession.objects.filter(subject__in=subjects.values(), section=section)
            .values_list("subject__subject_code", "session_date")
        )
        for week in range(WEEKS):
            for weekday, meeting in enumerate(TIMETABLE):
                day = FIRST_DAY + datetime.timedelta(weeks=week, days=weekday)
                for position, start_time in zip(meeting, START_TIMES):
                    if (codes[position], day) not in taken:
                        yield AttendanceSession(
                            subject=subjects[codes[position]], semester=semester, section=section, session_date=day,
                            start_time=start_time, status=AttendanceSession.State.CLOSED,
                            source=AttendanceSession.Source.MANUAL, require_liveness=False, created_by=admin,
                        )

    def demo_mark(self, session, student):
        """Random, but always the same for one student and class."""
        luck = random.Random(f"{student.roll_number} {session.subject.subject_code} {session.session_date}").random()
        came = luck < self.chances[student.roll_number]
        return Attendance.Mark.PRESENT if came else Attendance.Mark.ABSENT

    def seed_fees(self):
        """Goes through the same services as the pages, so the demo follows every fee rule."""
        admin = self.first_admin()
        if not admin:
            self.stdout.write("Fees: skipped, because a payment needs an Admin. Run createsuperuser, then this again.")
            return
        payments = []
        for entry, tuition in zip(COURSES, TUITION):
            course = Course.objects.get(
                department__department_name=entry["department"][0], course_name=entry["course"][0]
            )
            for semester in sorted({semester for semester, *_ in CLASSES}):
                for fee_type, amount, plans in (
                    ("Tuition fee", tuition, TUITION_PLANS), ("Examination fee", EXAM_FEE, EXAM_PLANS)
                ):
                    structure, _ = FeeStructure.objects.get_or_create(
                        course=course, academic_year=ACADEMIC_YEAR, semester=semester, fee_type=fee_type,
                        defaults={"amount": amount},
                    )
                    students = Student.objects.filter(
                        roll_number__in=self.chances, status=Status.ACTIVE, course=course, semester=semester
                    )
                    for fee in assign_fee(structure, students, due_date=COMING, by=admin):  # only the new ones
                        plan = plans[int(fee.student.roll_number[-3:]) % len(plans)]
                        payments += self.set_demo_plan(fee, plan, admin)
        # In the order of the dates, so the receipt numbers follow them.
        for number, (day, roll_number, fee, amount) in enumerate(sorted(payments, key=lambda row: row[:2])):
            mode = ("Cash", "UPI", "Bank")[number % 3]
            record_payment(
                fee, amount=amount, mode=mode, payment_date=day, by=admin,
                reference="" if mode == "Cash" else f"DEMO-{mode.upper()}-{number:04}",
            )
        self.stdout.write(f"Student fees: {StudentFee.objects.count()}, {len(payments)} new payments")

    def set_demo_plan(self, fee, plan, admin):
        """Sets the concession and dates, and returns the payments that are still to be recorded."""
        concession = self.percent_of(fee.total_amount, plan.get("concession", 0))
        net = fee.total_amount - concession
        parts = [(self.percent_of(net, percent), day) for percent, day in plan.get("parts", [])]
        set_terms(
            fee, concession=concession, due_date=plan.get("due"), installments=parts, reason=plan.get("reason", ""),
            by=admin,
        )
        return [(day, fee.student.roll_number, fee, self.percent_of(net, percent)) for percent, day in plan["payments"]]

    def percent_of(self, amount, percent):
        return (amount * percent / 100).quantize(PAISA)

    def seed_questions(self):
        course = Course.objects.get(
            department__department_name=COURSES[0]["department"][0], course_name=COURSES[0]["course"][0]
        )
        new = 0
        for code, units in DEMO_QUESTIONS.items():
            subject = Subject.objects.get(course=course, subject_code=code)
            for unit, questions in units.items():
                for question_type, marks, difficulty, bloom_level, text in questions:
                    _, created = Question.objects.get_or_create(
                        subject=subject, question_text=text,
                        defaults={
                            "unit_number": unit, "question_type": question_type, "marks": marks,
                            "difficulty": difficulty, "bloom_level": bloom_level, "course_outcome": f"CO{unit}",
                        },
                    )
                    new += created
        self.stdout.write(f"Questions: {Question.objects.count()}, {new} of them new")

    def seed_results(self):
        """The semesters each demo student has finished. Marks that exist are left as they are."""
        admin = self.first_admin()
        if not admin:
            self.stdout.write("Results: skipped, because they need an Admin. Run createsuperuser, then this again.")
            return
        subjects = {}
        for entry in COURSES:
            codes = [code for rows in entry["subjects"].values() for code, *_ in rows]
            for subject in Subject.objects.filter(course__course_name=entry["course"][0], subject_code__in=codes):
                subjects.setdefault(subject.course_id, []).append(subject)
        existing = set(ExamResult.objects.values_list("student", "subject"))
        entries = [
            (student, subject, *self.demo_marks(student, subject))
            for student in Student.objects.filter(roll_number__in=self.chances).order_by("roll_number")
            for subject in subjects.get(student.course_id, [])
            if subject.semester < student.semester and (student.pk, subject.pk) not in existing
        ]
        try:
            saved = save_results(entries, by=admin)
        except ResultError as error:  # the grade rules or pass marks were changed
            self.stdout.write(f"Results: skipped. {error}")
            return
        self.stdout.write(f"Results: {ExamResult.objects.count()}, {saved.added} of them new")

    def demo_marks(self, student, subject):
        """Random whole marks, but always the same for one student and subject."""
        luck = random.Random(f"{student.roll_number} {subject.subject_code}")
        level = MARK_LEVELS[int(student.roll_number[-3:]) % len(MARK_LEVELS)]
        internal_most = int(subject.maximum_marks * INTERNAL_SHARE)
        return [
            Decimal(round(most * min(max(luck.gauss(level, 0.08), 0), 1)))
            for most in (internal_most, subject.maximum_marks - internal_most)
        ]

    def seed_feedback(self):
        """Every second demo student. One who already gave feedback gets nothing more."""
        rows = [(position, *row) for position, row in enumerate(DEMO_FEEDBACK)] + EARLIER_FEEDBACK
        roll_numbers = sorted(self.chances)[::2]
        students = {
            student.roll_number: student
            for student in Student.objects.filter(roll_number__in=roll_numbers, feedback__isnull=True)
        }
        new = 0
        for position, rating, days, text in rows:
            if student := students.get(roll_numbers[position]):
                entry = CollegeFeedback.objects.create(student=student, rating=rating, feedback_text=text)
                # The date is set by itself when an entry is added, so it is moved afterwards.
                sent = LAST_FEEDBACK - datetime.timedelta(days=days, minutes=37 * position)
                CollegeFeedback.objects.filter(pk=entry.pk).update(submitted_date=sent)
                new += 1
        self.stdout.write(f"Feedback: {CollegeFeedback.objects.count()}, {new} of them new")
