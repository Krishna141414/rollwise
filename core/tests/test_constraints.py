"""The database itself has to refuse these, even if a form or service has a bug."""
import datetime

import pytest
from django.db import IntegrityError, transaction
from django.utils import timezone

from academics.models import Course, Subject
from attendance.models import Attendance, AttendanceSession, FaceConsent, StudentFace
from fees.models import FeePayment, FeeStructure, StudentFee
from feedback.models import CollegeFeedback
from papers.models import Question, QuestionPaper, QuestionPaperItem
from results.models import ExamResult

TODAY = datetime.date(2026, 12, 17)


def refuses(name, create):
    with pytest.raises(IntegrityError) as error, transaction.atomic():
        create()
    # SQLite names check constraints, but lists the columns for unique ones.
    assert name in str(error.value)


def test_academics(course, subject):
    refuses("courses.course_name", lambda: Course.objects.create(
        department=course.department, course_name=course.course_name, duration=4, total_semesters=8))
    refuses("subjects.subject_code", lambda: Subject.objects.create(
        course=course, semester=1, subject_code="CS301", subject_name="Copy", credits=3))
    refuses("subject_pass_marks_within_maximum", lambda: Subject.objects.create(
        course=course, semester=1, subject_code="CS101", subject_name="C", credits=3, maximum_marks=50, pass_marks=51))


def test_attendance_and_faces(student, subject, admin):
    session = AttendanceSession.objects.create(
        subject=subject, semester=3, section="A", session_date=TODAY, created_by=admin)
    mark = {"student": student, "session": session, "attendance_status": "Present"}
    refuses("confidence_only_for_face", lambda: Attendance.objects.create(
        **mark, recognition_method="Manual", confidence_score=0.9))
    Attendance.objects.create(**mark, recognition_method="Face", confidence_score=0.9)
    refuses("attendance.student_id", lambda: Attendance.objects.create(**mark, recognition_method="Manual"))

    StudentFace.objects.create(student=student, face_embedding_path="a.bin", status="Inactive")
    StudentFace.objects.create(student=student, face_embedding_path="b.bin")
    refuses("student_faces.student_id", lambda: StudentFace.objects.create(student=student, face_embedding_path="c.bin"))

    consent = {"student": student, "given_date": timezone.now(), "recorded_by": admin, "consent_version": "1"}
    FaceConsent.objects.create(**consent, withdrawn_date=timezone.now())
    FaceConsent.objects.create(**consent)
    refuses("face_consents.student_id", lambda: FaceConsent.objects.create(**consent))


def test_fees(student, course, admin):
    structure = FeeStructure.objects.create(
        course=course, academic_year="2026-27", semester=3, fee_type="Tuition", amount=1000)
    fee = {"student": student, "fee_structure": structure, "total_amount": 1000, "due_date": TODAY}
    refuses("concession_within_total", lambda: StudentFee.objects.create(**fee, concession=1001, net_amount=0))
    student_fee = StudentFee.objects.create(**fee, net_amount=1000)
    refuses("student_fees.student_id", lambda: StudentFee.objects.create(**fee, net_amount=1000))

    payment = {"student_fee": student_fee, "payment_date": TODAY, "recorded_by": admin, "receipt_number": "R1",
               "pending_after": 0}
    refuses("payment_above_zero", lambda: FeePayment.objects.create(**payment, amount_paid=0, payment_mode="Cash"))
    refuses("reference_needed_for_upi_and_bank", lambda: FeePayment.objects.create(
        **payment, amount_paid=1, payment_mode="UPI"))
    FeePayment.objects.create(**payment, amount_paid=1, payment_mode="Cash")
    refuses("fee_payments.receipt_number", lambda: FeePayment.objects.create(
        **payment, amount_paid=1, payment_mode="Cash"))


def test_papers(subject, admin):
    question = Question.objects.create(
        subject=subject, unit_number=1, question_text="Define a stack.", question_type="Short",
        difficulty="Easy", marks=2)
    paper = QuestionPaper.objects.create(
        subject=subject, exam_name="Mid term", exam_date=TODAY, duration=60, total_marks=2, pattern_json={},
        created_by=admin)
    QuestionPaperItem.objects.create(question_paper=paper, question=question, question_order=1, section_name="A")
    refuses("question_paper_items.question_id", lambda: QuestionPaperItem.objects.create(
        question_paper=paper, question=question, question_order=2, section_name="A"))


def test_results_and_feedback(student, subject):
    result = {"student": student, "subject": subject, "semester": 3, "external_marks": 50, "total_marks": 50,
              "grade": "C", "grade_points": 6, "credits_earned": 4, "result": "Pass"}
    refuses("marks_not_negative", lambda: ExamResult.objects.create(**result, internal_marks=-1))
    ExamResult.objects.create(**result, internal_marks=0)
    refuses("exam_results.student_id", lambda: ExamResult.objects.create(**result, internal_marks=0))
    refuses("rating_1_to_5", lambda: CollegeFeedback.objects.create(student=student, rating=6))
