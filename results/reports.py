from decimal import Decimal

from django import forms
from django.db.models import Q

from core.reports import Column, Figure, Report, ReportFilterForm

from .models import ExamResult
from .services import TENTH, percent_of, summarise


class ResultReportForm(ReportFilterForm):
    outcome = forms.ChoiceField(label="Result", choices=[("", "All results"), *ExamResult.Outcome.choices], required=False)


class ResultReport(Report):
    url_name = "report_results"
    title = "Exam results report"
    note = "One row for each student and subject. The figures count subject results, not students."
    empty = "No results yet", "Marks, grades and credits appear here after the first upload."
    form_class = ResultReportForm
    columns = [
        Column("Student", width=2.3, on_phone=True), Column("Roll number", width=1.3, under="{}"),
        Column("Subject", width=2.8), Column("Course", width=2.2, under="{}"),
        Column("Semester", "whole", 1, under="semester {}"), Column("Internal", "marks", 0.9),
        Column("External", "marks", 0.9), Column("Total", "marks", 0.8), Column("Maximum", "whole", 1),
        Column("Grade", width=0.7), Column("Credits", "marks", 0.8), Column("Result", "status", 0.8, on_phone=True),
    ]

    def load(self, chosen):
        found = ExamResult.objects.all()
        for name, lookup in (("course", "subject__course"), ("semester", "semester"), ("outcome", "result")):
            if chosen.get(name):
                found = found.filter(**{lookup: chosen[name]})
        if text := chosen.get("q"):
            found = found.filter(Q(student__user__name__icontains=text) | Q(student__roll_number__icontains=text))
        results = list(
            found.select_related("student__user", "subject__course")
            .order_by("student__roll_number", "semester", "subject__subject_code")
        )
        rows = [
            [result.student.user.name, result.student.roll_number, str(result.subject),
             result.subject.course.course_name, result.semester, result.internal_marks, result.external_marks, result.total_marks,
             result.subject.maximum_marks, result.grade, result.credits_earned, result.result]
            for result in results
        ]
        summary = summarise(results)
        return rows, [
            Figure("Results", summary.subjects), Figure("Passed", summary.passed),
            Figure("Failed", len(summary.failed_codes)),
            Figure("Pass rate", percent_of(Decimal(summary.passed), summary.subjects, TENTH) if results else None, "percent"),
            Figure("Students", len({result.student_id for result in results})),
        ], None
