from django import forms
from django.db.models import Q

from academics.models import Subject
from core.reports import Column, Figure, PeriodForm, Report, ReportFilterForm
from students.models import Student

from .forms import grouped_subjects
from .summaries import Tally, add_tallies, with_tallies

LOW = "Low attendance"


class AttendanceReportForm(PeriodForm, ReportFilterForm):
    subject = forms.ModelChoiceField(Subject.objects.all(), required=False)
    show = forms.ChoiceField(label="Students", choices=[("", "All students"), ("low", "Low attendance only")], required=False)

    field_order = ["q", "date_from", "date_to", "course", "semester", "subject", "show"]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["subject"].choices = [("", "All subjects"), *grouped_subjects(self.fields["subject"].queryset)]


class AttendanceReport(Report):
    url_name = "reports"
    title = "Attendance report"
    note = "Closed sessions of each active student's current semester. Students without a class here are left out."
    empty = "No classes yet", "Each student's attendance appears here after the first closed session."
    form_class = AttendanceReportForm
    columns = [
        Column("Student", width=2.4, on_phone=True), Column("Roll number", width=1.3, under="{}"),
        Column("Course", width=2.4), Column("Semester", "whole", 1, under="Semester {}"),
        Column("Section", width=0.9, under="section {}"), Column("Present", "whole", 0.9),
        Column("Absent", "whole", 0.9), Column("Classes", "whole", 0.9),
        Column("Attendance %", "percent", 1.2, on_phone=True), Column("Status", "status", 1.5),
    ]

    def load(self, chosen):
        classes = Q()
        for name, lookup in (("date_from", "session_date__gte"), ("date_to", "session_date__lte"), ("subject", "subject")):
            if chosen.get(name):
                classes &= Q(**{f"attendance__session__{lookup}": chosen[name]})
        found = Student.objects.filter(**{name: chosen[name] for name in ("course", "semester") if chosen.get(name)})
        if text := chosen.get("q"):
            found = found.filter(Q(user__name__icontains=text) | Q(roll_number__icontains=text))
        students = add_tallies(
            with_tallies(found, classes).filter(conducted__gt=0).select_related("user", "course").order_by("roll_number")
        )
        if chosen.get("show") == "low":
            students = [student for student in students if student.tally.is_low]
        rows = [
            [student.user.name, student.roll_number, student.course.course_name, student.semester, student.section,
             tally.attended, tally.conducted - tally.attended, tally.conducted, tally.percent, LOW if tally.is_low else ""]
            for student in students for tally in [student.tally]
        ]
        total = Tally(sum(row[5] for row in rows), sum(row[7] for row in rows))
        absent = total.conducted - total.attended
        figures = [
            Figure("Students", len(rows)), Figure(LOW, sum(student.tally.is_low for student in students)),
            Figure("Present", total.attended), Figure("Absent", absent), Figure("Attendance", total.percent, "percent"),
        ]
        return rows, figures, [
            "Total", None, None, None, None, total.attended, absent, total.conducted, total.percent, None,
        ]
