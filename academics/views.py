from dataclasses import dataclass
from urllib.parse import urlencode

from django import forms
from django.contrib import messages
from django.db.models import Count, Model, Q
from django.http import HttpResponseBadRequest
from django.shortcuts import get_object_or_404, redirect
from django.urls import reverse
from django.views import View
from django.views.generic import CreateView, ListView, UpdateView

from accounts.mixins import AdminRequiredMixin
from core.models import Status

from .forms import CourseForm, DepartmentForm, SubjectFilterForm, SubjectForm
from .models import Course, Department, Subject
from .services import save_subject, set_status


@dataclass(frozen=True)
class Kind:
    """What the shared add, edit and status pages need to know about each model."""

    noun: str
    model: type[Model]
    form_class: type[forms.ModelForm]
    list_name: str
    offered_for: str


DEPARTMENT = Kind("department", Department, DepartmentForm, "academics", "new courses and students")
COURSE = Kind("course", Course, CourseForm, "course_list", "new subjects and students")
SUBJECT = Kind("subject", Subject, SubjectForm, "subject_list", "new attendance sessions and question papers")


class DepartmentListView(AdminRequiredMixin, ListView):
    template_name = "academics/departments.html"
    paginate_by = 25
    queryset = Department.objects.order_by("department_name").annotate(
        course_count=Count("courses", distinct=True), student_count=Count("students", distinct=True)
    )


class CourseListView(AdminRequiredMixin, ListView):
    template_name = "academics/courses.html"
    paginate_by = 25
    queryset = (
        Course.objects.select_related("department")
        .order_by("department__department_name", "course_name")
        .annotate(subject_count=Count("subjects", distinct=True), student_count=Count("students", distinct=True))
    )


class SubjectListView(AdminRequiredMixin, ListView):
    template_name = "academics/subjects.html"
    paginate_by = 25

    def get_queryset(self):
        self.filters = SubjectFilterForm(self.request.GET)
        self.filters.is_valid()  # a filter that makes no sense is left out
        chosen = {name: value for name, value in self.filters.cleaned_data.items() if value}
        subjects = Subject.objects.select_related("course").order_by("course__course_name", "semester", "subject_code")
        text = chosen.pop("q", "")
        if text:
            subjects = subjects.filter(Q(subject_code__icontains=text) | Q(subject_name__icontains=text))
        return subjects.filter(**chosen)

    def get_context_data(self, **kwargs):
        return super().get_context_data(
            filters=self.filters, is_filtered=any(self.filters.cleaned_data.values()), **kwargs
        )


class RecordFormMixin(AdminRequiredMixin):
    kind: Kind = None
    template_name = "academics/form.html"

    def get_queryset(self):
        return self.kind.model.objects.all()

    def get_form_class(self):
        return self.kind.form_class

    def get_context_data(self, **kwargs):
        return super().get_context_data(kind=self.kind, list_url=reverse(self.kind.list_name), **kwargs)

    def get_success_url(self):
        url = reverse(self.kind.list_name)
        if self.kind is SUBJECT:  # subjects are added a class at a time, so stay on that class
            url += "?" + urlencode({"course": self.object.course_id, "semester": self.object.semester})
        return url


class RecordAddView(RecordFormMixin, CreateView):
    def get_initial(self):
        return {name: self.request.GET[name] for name in ("course", "semester") if name in self.request.GET}

    def form_valid(self, form):
        messages.success(self.request, f"{self.kind.noun.title()} added.")
        return super().form_valid(form)


class RecordEditView(RecordFormMixin, UpdateView):
    def get_context_data(self, **kwargs):
        # form.instance already holds the unsaved changes, so the heading needs the stored record.
        saved = self.get_object()
        status_url = reverse(f"{self.kind.noun}_status", args=[saved.pk])
        return super().get_context_data(saved=saved, saved_name=str(saved), status_url=status_url, **kwargs)

    def form_valid(self, form):
        messages.success(self.request, f"{self.kind.noun.title()} saved.")
        if self.kind is SUBJECT and form.leaves_old_results():
            messages.warning(self.request, "Saved results still use the old values. Open Results, then Grade rules, to update them.")
        if self.kind is SUBJECT:
            save_subject(form.instance, by=self.request.user)
            return redirect(self.get_success_url())
        return super().form_valid(form)


class RecordStatusView(AdminRequiredMixin, View):
    kind: Kind = None

    def post(self, request, pk):
        record = get_object_or_404(self.kind.model, pk=pk)
        status = request.POST.get("status")
        if status not in Status.values:
            return HttpResponseBadRequest("Unknown status.")
        set_status(record, status, by=request.user)
        word = "activated" if status == Status.ACTIVE else "deactivated"
        messages.success(request, f"{self.kind.noun.title()} {word}.")
        return redirect(f"{self.kind.noun}_edit", pk=pk)
