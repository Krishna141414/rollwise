from urllib.parse import urlencode

from django.contrib import messages
from django.db.models import Case, Count, Exists, OuterRef, Q, When
from django.http import FileResponse, Http404
from django.shortcuts import get_object_or_404, redirect
from django.urls import reverse
from django.utils.decorators import method_decorator
from django.utils.functional import cached_property
from django.utils.text import get_text_list, get_valid_filename, slugify
from django.views import View
from django.views.decorators.cache import never_cache
from django.views.generic import CreateView, DetailView, ListView, TemplateView, UpdateView

from academics.forms import SubjectFilterForm
from academics.models import Subject
from academics.views import Kind
from accounts.mixins import AdminRequiredMixin
from core.models import Status

from .forms import MapFilterForm, PaperFilterForm, PaperForm, QuestionFilterForm, QuestionForm, SectionFormSet
from .models import Question, QuestionPaper
from .paper_generator import LEVELS
from .services import (
    ALREADY_APPROVED, APPROVED, PaperError, approve_paper, coverage_map, delete_draft, delete_question, fingerprint,
    paper_content, paper_file, problem_with, question_stock, regenerate_paper, save_draft, summarise,
)

QUESTION = Kind("question", Question, QuestionForm, "question_bank", "new question papers")


# ---------- The question bank ----------


class QuestionListView(AdminRequiredMixin, ListView):
    template_name = "papers/questions.html"
    paginate_by = 25

    def get_queryset(self):
        self.filters = QuestionFilterForm(self.request.GET)
        self.filters.is_valid()  # a filter that makes no sense is left out
        chosen = {name: value for name, value in self.filters.cleaned_data.items() if value}
        text = chosen.pop("q", "")
        questions = Question.objects.filter(**chosen)
        if text:
            questions = questions.filter(question_text__icontains=text)
        return questions.select_related("subject").order_by("subject__subject_code", "subject_id", "unit_number", "pk")

    def get_context_data(self, **kwargs):
        subject = self.filters.cleaned_data.get("subject")
        return super().get_context_data(
            filters=self.filters, is_filtered=any(self.filters.cleaned_data.values()),
            subject_query=f"?subject={subject.pk}" if subject else "", **kwargs,
        )


class CoverageMapView(AdminRequiredMixin, TemplateView):
    template_name = "papers/map.html"

    def get_context_data(self, **kwargs):
        filters = MapFilterForm(self.request.GET)
        filters.is_valid()  # a filter that makes no sense is left out
        chosen = {name: value for name, value in filters.cleaned_data.items() if value}
        if "subject" not in chosen:  # open with the first subject that has questions
            chosen["subject"] = Subject.objects.order_by(
                Exists(Question.objects.filter(subject=OuterRef("pk"))).desc(), "subject_code", "pk"
            ).first()
        subject = chosen["subject"]
        if not subject:
            return super().get_context_data(subject_query="", **kwargs)
        filters = MapFilterForm(chosen | {"subject": subject.pk})
        fill_in = {"subject": subject.pk, **{name: chosen[name] for name in ("question_type", "marks") if name in chosen}}
        rows = coverage_map(Question.objects.filter(**chosen))
        for row in rows:
            for cell in row["cells"]:
                values = fill_in | {"unit_number": row["unit"], "difficulty": cell["difficulty"], "from": "map"}
                cell["url"] = reverse("question_add") + "?" + urlencode(values)
        return super().get_context_data(
            filters=filters, subject=subject, subject_query=f"?subject={subject.pk}", rows=rows, levels=LEVELS, total=sum(row["total"] for row in rows),
            gaps=sum(not cell["count"] for row in rows for cell in row["cells"]), cell_count=len(rows) * len(LEVELS),
            **kwargs,
        )


class QuestionFormMixin(AdminRequiredMixin):
    model = Question
    form_class = QuestionForm
    template_name = "papers/question_form.html"

    def get_success_url(self):
        return reverse("question_bank") + "?" + urlencode({"subject": self.object.subject_id})

    def form_valid(self, form):
        messages.success(self.request, self.message)
        return super().form_valid(form)


class QuestionAddView(QuestionFormMixin, CreateView):
    message = "Question added."
    from_link = ("subject", "unit_number", "question_type", "difficulty", "marks")

    @cached_property
    def map_url(self) -> str:
        """Back to the map with the same filters, for someone who came from one of its cells."""
        if self.request.GET.get("from") != "map":
            return ""
        filters = {name: self.request.GET[name] for name in ("subject", "question_type", "marks") if name in self.request.GET}
        return reverse("question_map") + "?" + urlencode(filters)

    def get_initial(self):
        return {name: self.request.GET[name] for name in self.from_link if name in self.request.GET}

    def get_context_data(self, **kwargs):
        return super().get_context_data(
            back_url=self.map_url or reverse("question_bank"), back_text="Coverage map" if self.map_url else "Question bank",
            **kwargs,
        )

    def get_success_url(self):
        return self.map_url or super().get_success_url()


class QuestionEditView(QuestionFormMixin, UpdateView):
    message = "Question saved."

    def get_context_data(self, **kwargs):
        # form.instance already holds the unsaved changes, so the status comes from the stored record.
        return super().get_context_data(
            saved=self.get_object(), back_url=reverse("question_bank"), back_text="Question bank", **kwargs
        )


class QuestionDeleteView(AdminRequiredMixin, View):
    def post(self, request, pk):
        question = get_object_or_404(Question, pk=pk)
        subject_id = question.subject_id
        try:
            delete_question(question)
        except PaperError as error:
            messages.error(request, str(error))
            return redirect("question_edit", pk=pk)
        messages.success(request, "Question deleted.")
        return redirect(reverse("question_bank") + "?" + urlencode({"subject": subject_id}))


# ---------- Making a paper ----------


class PaperListView(AdminRequiredMixin, ListView):
    template_name = "papers/list.html"
    paginate_by = 25

    def get_queryset(self):
        self.filters = PaperFilterForm(self.request.GET)
        self.filters.is_valid()  # a filter that makes no sense is left out
        chosen = {name: value for name, value in self.filters.cleaned_data.items() if value}
        text, status = chosen.pop("q", ""), chosen.pop("status", "")
        papers = QuestionPaper.objects.filter(**{f"subject__{name}": value for name, value in chosen.items()})
        if status:
            papers = papers.filter(status=status)
        if text:
            papers = papers.filter(
                Q(exam_name__icontains=text) | Q(subject__subject_code__icontains=text)
                | Q(subject__subject_name__icontains=text)
            )
        return papers.select_related("subject__course").order_by("-created_date", "-pk")

    def get_context_data(self, **kwargs):
        return super().get_context_data(
            filters=self.filters, is_filtered=any(self.filters.cleaned_data.values()), **kwargs
        )


STEPS = ["Subject", "Exam details", "Sections", "Units and difficulty"]


def subjects_for_papers():
    return Subject.objects.filter(status=Status.ACTIVE, course__status=Status.ACTIVE)


class PaperSubjectView(AdminRequiredMixin, ListView):
    """The first step. The later ones need the questions of the subject."""

    template_name = "papers/choose_subject.html"
    paginate_by = 25
    extra_context = {"steps": STEPS}

    def get_queryset(self):
        self.filters = SubjectFilterForm(self.request.GET)
        self.filters.is_valid()  # a filter that makes no sense is left out
        chosen = {name: value for name, value in self.filters.cleaned_data.items() if value}
        text = chosen.pop("q", "")
        subjects = subjects_for_papers().filter(**chosen)
        if text:
            subjects = subjects.filter(Q(subject_code__icontains=text) | Q(subject_name__icontains=text))
        active = Count("questions", filter=Q(questions__status=Status.ACTIVE))
        return subjects.select_related("course").annotate(question_count=active).order_by(
            Case(When(question_count__gt=0, then=0), default=1),  # the ones a paper can be made for
            "course__course_name", "semester", "subject_code"
        )

    def get_context_data(self, **kwargs):
        return super().get_context_data(
            filters=self.filters, is_filtered=any(self.filters.cleaned_data.values()), **kwargs
        )


class PaperFormView(AdminRequiredMixin, TemplateView):
    """Exam details, sections, units and difficulty. One form, which the script shows as steps."""

    template_name = "papers/paper_form.html"
    paper: QuestionPaper

    @cached_property
    def map_rows(self) -> list[dict]:
        return coverage_map(Question.objects.filter(subject=self.paper.subject))

    def make_form(self, data=None) -> PaperForm:
        return PaperForm(data, units=[row["unit"] for row in self.map_rows], initial=self.first_values())

    def first_values(self) -> dict:
        return {
            "duration": 90, "easy": 40, "medium": 40, "hard": 20, "skip_recent_papers": 2,
            "units": [row["unit"] for row in self.map_rows if row["total"]],
        }

    def first_sections(self) -> list[dict]:
        return [{"type": Question.Type.SHORT}, {"type": Question.Type.LONG}]

    def get_context_data(self, **kwargs):
        kwargs.setdefault("form", self.make_form())
        kwargs.setdefault("rows", SectionFormSet(initial=self.first_sections()))
        return super().get_context_data(
            subject=self.paper.subject, steps=STEPS, stock=question_stock(self.paper.subject),
            question_count=sum(row["total"] for row in self.map_rows), cancel_url=self.cancel_url(), **kwargs,
        )

    def post(self, request, *args, **kwargs):
        form, rows = self.make_form(request.POST), SectionFormSet(request.POST)
        form_is_right, rows_are_right = form.is_valid(), rows.is_valid()
        if form_is_right and rows_are_right:
            paper, chosen = self.paper, form.cleaned_data
            for name in ("exam_name", "exam_date", "duration", "total_marks"):
                setattr(paper, name, chosen[name])
            paper.pattern_json = {
                "sections": rows.sections(), "units": sorted(chosen["units"]), "difficulty": form.difficulty(),
                "skip_recent_papers": chosen["skip_recent_papers"],
            }
            try:
                return just_drawn(save_draft(paper))
            except PaperError as error:
                form.add_error(None, str(error))
        return self.render_to_response(self.get_context_data(form=form, rows=rows))


def just_drawn(paper: QuestionPaper):
    """The page of the paper, told to show how the new questions come in."""
    return redirect(reverse("paper_detail", args=[paper.pk]) + "?drawn=1")


class PaperAddView(PaperFormView):
    @cached_property
    def paper(self) -> QuestionPaper:
        subject = get_object_or_404(subjects_for_papers().select_related("course"), pk=self.kwargs["pk"])
        return QuestionPaper(subject=subject, created_by=self.request.user)

    def cancel_url(self) -> str:
        return reverse("paper_list")


def papers_with_subject():
    return QuestionPaper.objects.select_related("subject__course", "created_by")


@method_decorator(never_cache, name="dispatch")
class PaperEditView(PaperFormView):
    @cached_property
    def paper(self) -> QuestionPaper:
        return get_object_or_404(papers_with_subject(), pk=self.kwargs["pk"])

    @cached_property
    def stored(self) -> QuestionPaper:
        return papers_with_subject().get(pk=self.paper.pk)

    def dispatch(self, request, *args, **kwargs):
        if self.test_func() and self.paper.status == APPROVED:
            messages.error(request, ALREADY_APPROVED)
            return redirect("paper_detail", pk=self.paper.pk)
        return super().dispatch(request, *args, **kwargs)

    def first_values(self) -> dict:
        pattern = self.stored.pattern_json
        return {
            **{name: getattr(self.stored, name) for name in ("exam_name", "exam_date", "duration", "total_marks")},
            **{level.lower(): pattern["difficulty"][level] for level in LEVELS},
            "units": pattern["units"], "skip_recent_papers": pattern["skip_recent_papers"],
        }

    def first_sections(self) -> list[dict]:
        return self.stored.pattern_json["sections"]

    def cancel_url(self) -> str:
        return reverse("paper_detail", args=[self.paper.pk])


# ---------- Preview, regenerate, approve, PDF ----------


@method_decorator(never_cache, name="dispatch")  # an exam paper is secret, so Back after logging out must not show it
class PaperDetailView(AdminRequiredMixin, DetailView):
    template_name = "papers/detail.html"
    context_object_name = "paper"

    def get_queryset(self):
        return papers_with_subject()

    def get_context_data(self, **kwargs):
        content, summary = paper_content(self.object), summarise(self.object)
        is_draft = self.object.status != APPROVED
        empty = [str(unit) for unit in summary["empty_units"]] if is_draft else []
        return super().get_context_data(
            content=content, summary=summary, seen=fingerprint(content), is_draft=is_draft,
            question_count=sum(len(section["questions"]) for section in content["sections"]),
            problem=problem_with(self.object) if is_draft else "",
            empty_units=f"unit{'s' if len(empty) > 1 else ''} {get_text_list(empty, 'or')}" if empty else "", **kwargs,
        )


class PaperRegenerateView(AdminRequiredMixin, View):
    def post(self, request, pk):
        paper = get_object_or_404(papers_with_subject(), pk=pk)
        before = set(paper.items.values_list("question_id", flat=True))
        try:
            regenerate_paper(paper)
        except PaperError as error:
            messages.error(request, str(error))
            return redirect("paper_detail", pk=pk)
        after = set(paper.items.values_list("question_id", flat=True))
        new = len(after - before)
        messages.success(
            request, f"{new} of {len(after)} questions are new." if new
            else "The same questions were picked. The bank has few others that fit this pattern.",
        )
        return just_drawn(paper)


class PaperApproveView(AdminRequiredMixin, View):
    def post(self, request, pk):
        paper = get_object_or_404(papers_with_subject(), pk=pk)
        try:
            approve_paper(paper, seen=request.POST.get("seen", ""), by=request.user)
        except PaperError as error:
            messages.error(request, str(error))
        else:
            messages.success(request, "Question paper approved. Its PDF is ready.")
        return redirect("paper_detail", pk=pk)


class PaperDeleteView(AdminRequiredMixin, View):
    def post(self, request, pk):
        try:
            delete_draft(get_object_or_404(papers_with_subject(), pk=pk), by=request.user)
        except PaperError as error:
            messages.error(request, str(error))
            return redirect("paper_detail", pk=pk)
        messages.success(request, "Draft deleted.")
        return redirect("paper_list")


@method_decorator(never_cache, name="dispatch")
class PaperPdfView(AdminRequiredMixin, View):
    def get(self, request, pk):
        paper = get_object_or_404(papers_with_subject(), pk=pk)
        if paper.status != APPROVED:
            raise Http404
        content = paper.approved_copy
        name = get_valid_filename(f"{content['subject_code']}-{slugify(content['exam_name']) or 'paper'}.pdf")
        return FileResponse(
            paper_file(paper).open("rb"), content_type="application/pdf", as_attachment="download" in request.GET, filename=name
        )
