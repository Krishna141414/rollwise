import datetime
import re
from collections import Counter
from decimal import Decimal

import pytest
from django.core.management import CommandError, call_command
from django.db.models import Count

from academics.models import Course, Department, Subject
from attendance.models import Attendance, AttendanceSession, FaceConsent, StudentFace
from attendance.summaries import low_attendance, overall_tally
from core.models import AuditLog
from core.pdf import unprintable
from feedback.models import CollegeFeedback
from feedback.services import rating_summary
from fees.models import FeeInstallment, FeePayment, FeeStructure, StudentFee
from fees.services import describe_fee, fees_with_details, record_payment, with_accounts
from papers.forms import same_words
from papers.models import Question, QuestionPaper
from papers.services import paper_content, save_draft
from results.models import ExamResult, GradeRule
from results.services import active_rules, changes_from
from students.models import Student
from students.services import create_student

pytestmark = pytest.mark.django_db

MODELS = (GradeRule, Department, Course, Subject, Student)


def test_refuses_outside_demo_mode(settings):
    settings.DEMO_MODE = False
    with pytest.raises(CommandError, match="DEMO_MODE"):
        call_command("seed_demo")
    assert not Department.objects.exists()


def test_running_twice_adds_nothing_and_keeps_edits(settings):
    settings.DEMO_MODE = True
    call_command("seed_demo")
    counts = [model.objects.count() for model in MODELS]
    GradeRule.objects.filter(grade="A").update(min_percent=82)

    call_command("seed_demo")

    assert [model.objects.count() for model in MODELS] == counts
    assert counts[0] == 7 and counts[2] == 3
    assert GradeRule.objects.get(grade="A").min_percent == 82
    for record in (*Course.objects.all(), *Subject.objects.select_related("course")):
        record.full_clean()


def test_adds_60_made_up_students_in_3_courses(settings, capsys):
    settings.DEMO_MODE = True
    call_command("seed_demo")
    students = Student.objects.select_related("user", "course", "department")
    assert len(students) == 60
    assert sorted(students.values_list("course").annotate(Count("pk")).values_list("pk__count", flat=True)) == [20] * 3
    assert len({student.user.name for student in students}) == 60
    for student in students:
        student.full_clean()
        assert student.user.email.endswith("@example.com") and student.user.must_change_password

    logins = re.findall(r"^  (\S+)  (\S+)$", capsys.readouterr().out, re.MULTILINE)
    assert len(logins) == 3
    for roll_number, password in logins:
        assert Student.objects.get(roll_number=roll_number).user.check_password(password)
    call_command("seed_demo")
    assert not re.findall(r"^  (\S+)  (\S+)$", capsys.readouterr().out, re.MULTILINE)


# ---------- Attendance ----------


@pytest.fixture
def seeded(settings, admin):
    settings.DEMO_MODE = True
    settings.LOW_ATTENDANCE_PERCENT = 75
    call_command("seed_demo")
    return admin


def all_marks():
    return list(
        Attendance.objects.order_by("session__subject__subject_code", "session__section", "session__session_date", "student__roll_number")
        .values_list("session__subject__subject_code", "session__session_date", "student__roll_number", "attendance_status")
    )


def test_adds_six_weeks_of_closed_sessions(seeded):
    sessions = AttendanceSession.objects.select_related("subject")
    days = sorted({session.session_date for session in sessions})
    assert len(days) == 30 and days[-1] - days[0] == datetime.timedelta(days=39)  # Monday to Friday, six times
    assert all(day.weekday() < 5 for day in days)
    for session in sessions:
        session.full_clean()
        assert session.status == "Closed" and session.source == "Manual" and session.semester == session.subject.semester
        assert not session.require_liveness and session.created_by == seeded
    slots = [(s.subject.course_id, s.semester, s.section, s.session_date, s.start_time) for s in sessions]
    assert len(set(slots)) == len(slots)  # no class is in two places at once


def test_every_student_has_a_mark_in_each_session_of_the_class(seeded):
    for student in Student.objects.all():
        held = AttendanceSession.objects.filter(
            subject__course=student.course, semester=student.semester, section=student.section
        ).count()
        assert held and overall_tally(student).conducted == held
    assert not Attendance.objects.exclude(recognition_method="Manual").exists()


def test_attendance_is_a_mix_of_good_and_low(seeded):
    low = low_attendance()
    assert 6 <= len(low) <= 20
    assert len({(student.course_id, student.semester, student.section) for student in low}) >= 6
    assert any(overall_tally(student).percent >= 95 for student in Student.objects.all())


def test_sessions_add_no_face_or_consent(seeded):
    assert not StudentFace.objects.exists() and not FaceConsent.objects.exists()


def test_the_same_marks_come_out_each_time(seeded):
    first = all_marks()
    assert first
    Attendance.objects.all().delete()
    AttendanceSession.objects.all().delete()
    call_command("seed_demo")
    assert all_marks() == first


def test_running_again_keeps_corrections_and_other_sessions(seeded):
    corrected = Attendance.objects.filter(attendance_status="Present").first()
    Attendance.objects.filter(pk=corrected.pk).update(attendance_status="Absent")
    subject = Subject.objects.get(subject_code="CS301")
    own = AttendanceSession.objects.create(
        subject=subject, semester=3, section="A", session_date=datetime.date(2026, 12, 22),
        start_time=datetime.time(21, 1), created_by=seeded,
    )
    before = all_marks()
    sessions = AttendanceSession.objects.count()
    call_command("seed_demo")
    assert all_marks() == before and AttendanceSession.objects.count() == sessions
    own.refresh_from_db()
    assert own.status == "Open" and not own.attendance.exists()


def test_a_student_who_is_not_demo_data_gets_no_marks(settings, admin):
    settings.DEMO_MODE = True
    call_command("seed_demo")
    Attendance.objects.all().delete()
    AttendanceSession.objects.all().delete()
    student, _ = create_student(
        roll_number="REAL1", name="Ravi Rao", email="ravi@example.com", course=Course.objects.get(course_name="B.Tech Computer Science"),
        semester=3, section="A", academic_year="2026-27", admission_year=2025,
    )
    call_command("seed_demo")
    assert Attendance.objects.exists() and not student.attendance.exists()


def test_without_an_admin_the_sessions_wait(settings, capsys):
    settings.DEMO_MODE = True
    call_command("seed_demo")
    assert "createsuperuser" in capsys.readouterr().out
    assert Student.objects.count() == 60 and not AttendanceSession.objects.exists()


# ---------- Fees ----------


def test_fees_come_in_every_state(seeded):
    today = datetime.date(2026, 12, 24)
    fees = with_accounts(fees_with_details())
    assert len(fees) == 120 and {fee.student.status for fee in fees} == {"Active"}
    accounts = {fee.pk: describe_fee(fee, today) for fee in fees}
    kinds = Counter(
        (fee.status, accounts[fee.pk].is_overdue, fee.concession > 0, accounts[fee.pk].has_installments) for fee in fees
    )
    for kind in (
        ("Paid", False, False, False), ("Paid", False, True, False), ("Paid", False, False, True),
        ("Partial", True, False, False), ("Partial", False, False, True), ("Partial", True, True, True),
        ("Pending", True, False, False), ("Pending", False, False, False),
    ):
        assert kinds[kind] >= 3, kind
    for fee in fees:
        assert fee.status == accounts[fee.pk].status and fee.net_amount == fee.total_amount - fee.concession
        assert fee.account.pending >= 0
        planned = [part.amount for part in fee.installments.all()]
        assert not planned or sum(planned) == fee.net_amount


def test_demo_payments_look_like_recorded_ones(seeded):
    payments = list(FeePayment.objects.order_by("pk"))
    assert {payment.payment_mode for payment in payments} == {"Cash", "UPI", "Bank"}
    assert [payment.payment_date for payment in payments] == sorted(payment.payment_date for payment in payments)
    assert max(payment.payment_date for payment in payments) <= datetime.date(2026, 12, 20)
    for payment in payments:
        payment.full_clean()


def test_running_again_adds_no_fee_and_keeps_payments(seeded):
    def everything():
        return [list(model.objects.order_by("pk").values_list()) for model in (FeeStructure, StudentFee, FeeInstallment, FeePayment)]

    fee = StudentFee.objects.filter(status="Pending").first()
    record_payment(fee, amount=Decimal("1.00"), mode="Cash", payment_date=datetime.date(2026, 12, 20), by=seeded)
    before = everything()
    call_command("seed_demo")
    assert everything() == before


def test_a_student_who_is_not_demo_data_gets_no_fee(settings, admin):
    settings.DEMO_MODE = True
    call_command("seed_demo")
    student, _ = create_student(
        roll_number="REAL1", name="Ravi Rao", email="ravi@example.com",
        course=Course.objects.get(course_name="B.Tech Computer Science"), semester=3, section="A",
        academic_year="2026-27", admission_year=2025,
    )
    call_command("seed_demo")
    assert not student.fees.exists()


# ---------- Questions ----------


def test_questions_cover_every_unit_type_and_level_but_one(seeded):
    assert Question.objects.count() >= 120
    subjects = Subject.objects.filter(questions__isnull=False).distinct().order_by("subject_code")
    assert [subject.subject_code for subject in subjects] == ["CS301", "CS302"]
    kinds = {(question.question_type, question.marks) for question in Question.objects.all()}
    assert kinds == {("Short", 2), ("Long", 5), ("Long", 10)}
    empty = [
        (subject.subject_code, unit, level, kind)
        for subject in subjects for unit in range(1, 6) for level in ("Easy", "Medium", "Hard") for kind in kinds
        if not subject.questions.filter(
            unit_number=unit, difficulty=level, question_type=kind[0], marks=kind[1]
        ).exists()
    ]
    assert {(code, unit, level) for code, unit, level, _ in empty} == {("CS301", 5, "Hard")}


def test_every_demo_question_is_one_the_form_would_accept(seeded):
    questions = list(Question.objects.all())
    assert len({same_words(question.question_text) for question in questions}) == len(questions)
    for question in questions:
        assert not unprintable(question.question_text), question.question_text
        assert question.course_outcome and question.bloom_level
        assert question.question_text == question.question_text.strip() and question.question_text[-1] in ".?;}", question


def test_a_paper_can_be_made_from_the_demo_questions(seeded, admin):
    for subject in Subject.objects.filter(questions__isnull=False).distinct():
        paper = save_draft(QuestionPaper(
            subject=subject, exam_name="Model exam", exam_date=datetime.date(2027, 1, 18), duration=180, total_marks=70,
            created_by=admin, pattern_json={
                "sections": [
                    {"name": "A", "type": "Short", "count": 10, "marks_each": 2},
                    {"name": "B", "type": "Long", "count": 4, "marks_each": 5},
                    {"name": "C", "type": "Long", "count": 3, "marks_each": 10},
                ],
                "units": [1, 2, 3, 4, 5], "difficulty": {"Easy": 40, "Medium": 40, "Hard": 20}, "skip_recent_papers": 2,
            },
        ))
        assert paper.items.count() == 17 and paper_content(paper)["has_tags"]


def test_running_again_adds_no_question_and_keeps_changes(seeded, admin):
    count, first = Question.objects.count(), Question.objects.first()
    Question.objects.filter(pk=first.pk).update(status="Inactive", marks=3)
    call_command("seed_demo")
    first.refresh_from_db()
    assert Question.objects.count() == count and (first.status, first.marks) == ("Inactive", 3)


# ---------- Results and feedback ----------


def test_results_cover_two_semesters_with_some_fails(seeded):
    results = ExamResult.objects.select_related("student", "subject")
    assert {result.semester for result in results} == {1, 2} and len(results) == 42 * 8
    failed = [result for result in results if result.result == "Fail"]
    assert 0.05 < len(failed) / len(results) < 0.2 and {result.semester for result in failed} == {1, 2}
    assert len({result.student for result in failed}) < 21  # most students pass everything
    assert {result.grade for result in results} == {rule.grade for rule in active_rules()}
    assert changes_from(active_rules()) == []
    for result in results:
        result.full_clean()
        assert result.semester < result.student.semester and result.subject.course_id == result.student.course_id


def test_about_half_the_students_gave_feedback(seeded):
    entries = list(CollegeFeedback.objects.order_by("submitted_date"))
    summary = rating_summary()
    assert summary.students == 30 and len(entries) > 30 and 3 < summary.average < 4.5
    assert all(summary.counts.values())
    assert entries[-1].submitted_date.date() <= datetime.date(2026, 12, 23)
    assert any(entry.feedback_text for entry in entries) and not all(entry.feedback_text for entry in entries)
    comments = [entry.feedback_text for entry in entries if entry.feedback_text]
    assert len(set(comments)) == len(comments)


def test_running_again_adds_no_result_or_feedback_and_keeps_changes(seeded):
    def everything():
        return [list(model.objects.order_by("pk").values_list()) for model in (ExamResult, CollegeFeedback, AuditLog)]

    ExamResult.objects.filter(pk=ExamResult.objects.first().pk).update(internal_marks=1, total_marks=2)
    CollegeFeedback.objects.create(student=Student.objects.get(roll_number="CS25001"), rating=1)
    before = everything()
    call_command("seed_demo")
    assert everything() == before


def test_a_student_who_is_not_demo_data_gets_no_result_or_feedback(seeded):
    student, _ = create_student(
        roll_number="REAL1", name="Ravi Rao", email="ravi@example.com",
        course=Course.objects.get(course_name="B.Tech Computer Science"), semester=3, section="A",
        academic_year="2026-27", admission_year=2025,
    )
    call_command("seed_demo")
    assert not student.results.exists() and not student.feedback.exists()


def test_rules_that_cannot_grade_the_demo_marks_stop_only_the_results(settings, admin, capsys):
    settings.DEMO_MODE = True
    for grade, percent, points in (("A+", 90, 10), ("A", 80, 9), ("B+", 70, 8), ("B", 60, 7), ("C", 50, 6), ("D", 45, 5), ("F", 0, 0)):
        GradeRule.objects.create(grade=grade, min_percent=percent, grade_points=points)
    call_command("seed_demo")
    assert "Results: skipped." in capsys.readouterr().out
    assert not ExamResult.objects.exists() and CollegeFeedback.objects.exists()
