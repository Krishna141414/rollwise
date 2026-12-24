from django.contrib import messages
from django.db.models import Exists, OuterRef, Prefetch, Q
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils.functional import cached_property
from django.views.generic import FormView, ListView, TemplateView, View

from academics.models import Subject
from accounts.mixins import AdminRequiredMixin, StudentRequiredMixin
from core.import_views import ExcelImportView, TemplateDownloadView
from students.models import Student

from .excel_import import ResultImport
from .forms import MarksForm, ResultFilterForm, ResultUploadForm, RuleFormSet, SheetForm
from .models import ExamResult
from .services import (
    ResultError, active_rules, by_semester, change_marks, changes_from, fingerprint, number_text, results_of, save_rules,
    summarise,
)

FAILED = Exists(ExamResult.objects.filter(student=OuterRef("pk"), result=ExamResult.Outcome.FAIL))


def students_with_results(results):
    """Each student with these results loaded, in one extra query."""
    loaded = Prefetch("results", results.select_related("subject").order_by("semester", "subject__subject_code"), "loaded")
    return (
        Student.objects.filter(Exists(results.filter(student=OuterRef("pk"))))
        .select_related("user", "course").prefetch_related(loaded).order_by("roll_number")
    )


# ---------- Lists for the Admin ----------


class ResultListView(AdminRequiredMixin, ListView):
    template_name = "results/list.html"
    paginate_by = 25

    def get_queryset(self):
        self.filters = ResultFilterForm(self.request.GET)
        self.filters.is_valid()  # a filter that makes no sense is left out
        chosen = {name: value for name, value in self.filters.cleaned_data.items() if value}
        text, outcome = chosen.pop("q", ""), chosen.pop("outcome", "")
        students = students_with_results(ExamResult.objects.all()).filter(**chosen)
        if text:
            students = students.filter(Q(user__name__icontains=text) | Q(roll_number__icontains=text))
        if outcome:
            students = students.filter(FAILED if outcome == "failed" else ~FAILED)
        return students

    def get_context_data(self, **kwargs):
        context = super().get_context_data(
            filters=self.filters, is_filtered=any(self.filters.cleaned_data.values()), **kwargs
        )
        for student in context["page_obj"]:
            student.summary = summarise(student.loaded)
        return context


class SemesterView(AdminRequiredMixin, ListView):
    """The mark sheet of one course and semester: students down, subjects across."""

    template_name = "results/semester.html"
    paginate_by = 25

    def get_queryset(self):
        form = SheetForm(self.request.GET)
        if form.is_valid():
            self.course, self.semester = form.cleaned_data["course"], form.cleaned_data["semester"]
        else:  # open with the newest results of the first course
            first = ExamResult.objects.select_related("subject__course").order_by(
                "subject__course__course_name", "-semester"
            ).first()
            self.course, self.semester = (first.subject.course, first.semester) if first else (None, None)
        self.results = ExamResult.objects.filter(subject__course=self.course, semester=self.semester)
        return students_with_results(self.results)

    def get_context_data(self, **kwargs):
        context = super().get_context_data(
            course=self.course, semester=self.semester, has_results=ExamResult.objects.exists(),
            form=SheetForm(initial={"course": self.course, "semester": self.semester}), **kwargs,
        )
        subjects = list(Subject.objects.filter(Exists(self.results.filter(subject=OuterRef("pk")))).order_by("subject_code"))
        outcomes = list(self.results.values_list("subject", "result"))
        for subject in subjects:
            subject.taken = sum(taken == subject.pk for taken, _ in outcomes)
            subject.passed = outcomes.count((subject.pk, ExamResult.Outcome.PASS))
        for student in context["page_obj"]:
            found = {result.subject_id: result for result in student.loaded}
            student.cells = [found.get(subject.pk) for subject in subjects]
            student.summary = summarise(student.loaded)
        return context | {"subjects": subjects}


class StudentResultsView(AdminRequiredMixin, TemplateView):
    template_name = "results/student.html"

    def get_context_data(self, **kwargs):
        student = get_object_or_404(Student.objects.select_related("user", "course"), pk=self.kwargs["pk"])
        results = results_of(student)
        return super().get_context_data(
            student=student, semesters=by_semester(results), summary=summarise(results), **kwargs
        )


class ResultEditView(AdminRequiredMixin, FormView):
    form_class = MarksForm
    template_name = "results/edit.html"

    @cached_property
    def result(self) -> ExamResult:
        return get_object_or_404(ExamResult.objects.select_related("student__user", "subject"), pk=self.kwargs["pk"])

    def get_form_kwargs(self):
        initial = {name: getattr(self.result, name) for name in ("internal_marks", "external_marks")}
        return super().get_form_kwargs() | {"subject": self.result.subject, "initial": initial}

    def get_context_data(self, **kwargs):
        return super().get_context_data(result=self.result, **kwargs)

    def form_valid(self, form):
        marks = form.cleaned_data
        try:
            change_marks(
                self.result, marks["internal_marks"], marks["external_marks"], by=self.request.user, reason=marks["reason"]
            )
        except ResultError as error:
            form.add_error(None, str(error))
            return self.form_invalid(form)
        self.result.refresh_from_db()
        messages.success(
            self.request,
            f"{self.result.subject.subject_code} saved: {number_text(self.result.total_marks)} of "
            f"{self.result.subject.maximum_marks}, grade {self.result.grade}, {self.result.result}.",
        )
        return redirect("result_student", pk=self.result.student_id)


# ---------- Excel upload ----------


class ResultImportView(ExcelImportView):
    definition = ResultImport
    form_class = ResultUploadForm
    upload_template = "results/import_upload.html"
    preview_template = "results/import_preview.html"
    done_template = "results/import_done.html"

    def preview_context(self, result):
        changed = [row for row in result.good if row.data["changes"]]
        same = sum(row.data["result"] is not None for row in result.good) - len(changed)
        return {
            "changed": changed, "same": same, "new": len(result.good) - len(changed) - same,
            "seen": self.fingerprint(changed),
        }

    @staticmethod
    def fingerprint(changed) -> str:
        return fingerprint([(row.data["result"], row.data["grading"]) for row in changed]) if changed else ""

    def confirm(self):
        """Marks that are overwritten have to be the ones that were on the screen."""
        pending = self.find_pending()
        if pending and self.preview_context(self.check(pending))["seen"] != self.request.POST.get("seen", ""):
            messages.error(self.request, "Saved marks changed while this page was open. Look at the new list, then save again.")
            return redirect(self.request.path)
        return super().confirm()

    def done_context(self, saved):
        return {"saved": saved}


class ResultTemplateView(TemplateDownloadView):
    definition = ResultImport


# ---------- Grade rules ----------


class GradeRulesView(AdminRequiredMixin, View):
    """All rules are saved together, because one of them alone can leave a gap."""

    def get(self, request):
        rules = active_rules()
        names = ("grade", "min_percent", "grade_points")
        rows = RuleFormSet(initial=[{name: getattr(rule, name) for name in names} for rule in rules])
        try:
            context = {"outdated": len(changes_from(rules))}
        except ResultError as error:
            context = {"problem": str(error)}
        return self.show(rows, **context)

    def post(self, request):
        rows = RuleFormSet(request.POST)
        if not rows.is_valid():
            return self.show(rows)
        rules = rows.rules()
        try:
            changes = changes_from(rules)
            if changes and "confirm" not in request.POST:
                return self.ask(rows, changes)
            seen = request.POST.get("seen", "") if changes else fingerprint([])
            count = save_rules(rules, seen=seen, by=request.user)
        except ResultError as error:
            return self.show(rows, problem=str(error))
        recalculated = f"{count} result{'' if count == 1 else 's'} recalculated." if count else "No saved result changed."
        messages.success(request, f"Grade rules saved. {recalculated}")
        return redirect("grade_rules")

    def show(self, rows, **context):
        return render(self.request, "results/rules.html", {"rows": rows} | context)

    def ask(self, rows, changes, **context):
        return render(self.request, "results/rules_confirm.html", {
            "rows": rows, "rules": rows.rules(), "changes": changes[:CHANGES_SHOWN], "count": len(changes),
            "seen": fingerprint(changes),
        } | context)


CHANGES_SHOWN = 50


# ---------- The student's own page ----------


class MyResultsView(StudentRequiredMixin, TemplateView):
    template_name = "results/mine.html"

    def get_context_data(self, **kwargs):
        results = results_of(self.request.user.student)
        return super().get_context_data(semesters=by_semester(results), summary=summarise(results), **kwargs)
