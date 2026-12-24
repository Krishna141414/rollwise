import datetime
from decimal import Decimal

import pytest
from django.db import connection
from reportlab.pdfgen.textobject import PDFTextObject

from attendance.services import start_session
from fees.models import FeeStructure
from fees.services import assign_fee
from papers.models import Question, QuestionPaper
from papers.services import save_draft
from results.models import GradeRule
from results.services import save_results

from .made_up_college import build_college

TODAY = datetime.date(2026, 12, 24)


@pytest.fixture
def today(monkeypatch):
    """Everything that asks for the date gets this one, so due dates don't move."""
    from django.utils import timezone

    monkeypatch.setattr(timezone, "localdate", lambda value=None: TODAY if value is None else value.date())
    return TODAY


@pytest.fixture
def college(admin, today):
    build_college(admin, 60)


@pytest.fixture
def sql(db):
    """The rows of one plain SQL query, so a figure is compared with the tables and not with our own code."""

    def sql(query, *values):
        with connection.cursor() as cursor:
            cursor.execute(query, values)
            return cursor.fetchall()

    return sql


@pytest.fixture
def paise(sql):
    """An amount in whole paise, because SQLite would add up rupees as floats."""
    return lambda column, rest: sql(f"SELECT COALESCE(SUM(CAST(ROUND({column} * 100) AS INTEGER)), 0) FROM {rest}")[0][0]


@pytest.fixture
def office(client, admin):
    client.force_login(admin)
    return client


@pytest.fixture
def me(client, student):
    client.force_login(student.user)
    return client


@pytest.fixture
def printed(monkeypatch):
    """The words of each page while a PDF is made. The file itself only holds glyph numbers."""
    pages = {}
    write = PDFTextObject._formatText

    def remember(self, text):
        pages.setdefault(self._canvas.getPageNumber(), []).append(text if isinstance(text, str) else text.decode())
        return write(self, text)

    monkeypatch.setattr(PDFTextObject, "_formatText", remember)
    return pages


@pytest.fixture
def records(settings, tmp_path, admin, student, subject):
    """One record for every page that has an id in its address."""
    settings.PRIVATE_DIR = tmp_path
    structure = FeeStructure.objects.create(
        course=subject.course, academic_year="2026-27", semester=3, fee_type="Tuition fee", amount=Decimal("30000.00")
    )
    fee = assign_fee(structure, [student], due_date=datetime.date(2026, 12, 20), by=admin)[0]
    session = start_session(subject, "A", require_liveness=True, by=admin)[0]
    question = Question.objects.create(
        subject=subject, unit_number=1, question_text="What is a stack?", question_type="Short", difficulty="Easy", marks=2
    )
    paper = save_draft(QuestionPaper(
        subject=subject, exam_name="Class test", exam_date=datetime.date(2027, 1, 18), duration=30, total_marks=2,
        created_by=admin, pattern_json={
            "sections": [{"name": "A", "type": "Short", "count": 1, "marks_each": 2}], "units": [1],
            "difficulty": {"Easy": 100, "Medium": 0, "Hard": 0}, "skip_recent_papers": 0,
        },
    ))
    GradeRule.objects.bulk_create([GradeRule(grade="P", min_percent=40, grade_points=5), GradeRule(grade="F", min_percent=0, grade_points=0)])
    save_results([(student, subject, Decimal(30), Decimal(35))], by=admin)
    return {
        "result_student": [student.pk], "result_edit": [student.results.get().pk],
        "question_edit": [question.pk], "paper_set": [subject.pk], "paper_detail": [paper.pk], "paper_edit": [paper.pk],
        "department_edit": [subject.course.department_id], "course_edit": [subject.course_id], "subject_edit": [subject.pk],
        "student_detail": [student.pk], "student_edit": [student.pk], "face_register": [student.pk],
        "attendance_class": [subject.pk, "A"], "session_detail": [session.pk], "session_live": [session.pk],
        "fee_structure_edit": [structure.pk], "fee_detail": [fee.pk], "fee_pay": [fee.pk], "fee_terms": [fee.pk],
    }
