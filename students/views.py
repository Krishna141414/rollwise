from django.contrib import messages
from django.db.models import Q
from django.http import HttpResponseBadRequest
from django.shortcuts import get_object_or_404, redirect, render
from django.utils.decorators import method_decorator
from django.utils.functional import cached_property
from django.views import View
from django.views.decorators.cache import never_cache
from django.views.generic import DetailView, FormView, ListView

from accounts.mixins import AdminRequiredMixin, StudentRequiredMixin
from attendance.services import current_consent, current_face
from attendance.summaries import overall_tally, subject_tallies
from core.import_views import ExcelImportView, TemplateDownloadView, workbook_link
from core.models import Status
from core.money import ZERO
from fees.services import fees_of_student
from results.services import results_of, summarise

from .excel_import import StudentImport
from .forms import ContactForm, StudentFilterForm, StudentForm, StudentImportForm
from .models import Student
from .services import create_student, reset_password, set_student_status, update_student


def student_or_404(**lookup) -> Student:
    return get_object_or_404(Student.objects.select_related("user", "course", "department"), **lookup)


def contact_details(student: Student) -> dict:
    return {"mobile": student.user.mobile, "email": student.user.email}


class StudentListView(AdminRequiredMixin, ListView):
    template_name = "students/list.html"
    paginate_by = 25

    def get_queryset(self):
        self.filters = StudentFilterForm(self.request.GET)
        self.filters.is_valid()  # a filter that makes no sense is left out
        chosen = {name: value for name, value in self.filters.cleaned_data.items() if value}
        students = Student.objects.select_related("user", "course").order_by("roll_number")
        text = chosen.pop("q", "")
        if text:
            students = students.filter(
                Q(user__name__icontains=text)
                | Q(roll_number__icontains=text)
                | Q(course__course_name__icontains=text)
            )
        return students.filter(**chosen)

    def get_context_data(self, **kwargs):
        return super().get_context_data(
            filters=self.filters,
            is_filtered=any(self.filters.cleaned_data.values()),
            **kwargs,
        )


@method_decorator(never_cache, name="dispatch")  # the answer to a sent form shows the temporary password
class StudentAddView(AdminRequiredMixin, FormView):
    form_class = StudentForm
    template_name = "students/form.html"

    def form_valid(self, form):
        student, temporary_password = create_student(**form.cleaned_data)
        return show_temporary_password(self.request, student, temporary_password, "Student added")


def show_temporary_password(request, student: Student, temporary_password: str, heading: str):
    """Rendered directly instead of after a redirect, so the password is never stored anywhere."""
    context = {"student": student, "temporary_password": temporary_password, "heading": heading}
    return render(request, "students/temporary_password.html", context)


class StudentDetailView(AdminRequiredMixin, DetailView):
    queryset = Student.objects.select_related("user", "course", "department")
    template_name = "students/detail.html"

    def get_context_data(self, **kwargs):
        fees = fees_of_student(self.object)
        return super().get_context_data(
            face=current_face(self.object), consent=current_consent(self.object),
            overall=overall_tally(self.object), subjects=subject_tallies(self.object),
            fees=fees, fees_pending=sum((fee.account.pending for fee in fees), ZERO),
            results=summarise(results_of(self.object)), **kwargs,
        )


class StudentEditView(AdminRequiredMixin, FormView):
    form_class = StudentForm
    template_name = "students/form.html"

    @cached_property
    def student(self) -> Student:
        return student_or_404(pk=self.kwargs["pk"])

    def get_form_kwargs(self):
        details = {
            field: getattr(self.student, field)
            for field in ("roll_number", "course", "semester", "section", "academic_year", "admission_year")
        }
        initial = details | contact_details(self.student) | {"name": self.student.user.name}
        return super().get_form_kwargs() | {"user": self.student.user, "initial": initial}

    def get_context_data(self, **kwargs):
        return super().get_context_data(student=self.student, **kwargs)

    def form_valid(self, form):
        update_student(self.student, form.cleaned_data)
        messages.success(self.request, "Student saved.")
        return redirect("student_detail", pk=self.student.pk)


class StudentStatusView(AdminRequiredMixin, View):
    def post(self, request, pk):
        student = student_or_404(pk=pk)
        status = request.POST.get("status")
        if status not in Status.values:
            return HttpResponseBadRequest("Unknown status.")
        set_student_status(student, active=status == Status.ACTIVE, by=request.user)
        messages.success(request, f"Student {'activated' if status == Status.ACTIVE else 'deactivated'}.")
        return redirect("student_detail", pk=pk)


@method_decorator(never_cache, name="dispatch")
class ResetPasswordView(AdminRequiredMixin, View):
    def get(self, request, pk):
        return redirect("student_detail", pk=pk)

    def post(self, request, pk):
        student = student_or_404(pk=pk)
        temporary_password = reset_password(student, by=request.user)
        return show_temporary_password(request, student, temporary_password, "Password reset")


class StudentImportView(ExcelImportView):
    definition = StudentImport
    form_class = StudentImportForm
    upload_template = "students/import_upload.html"
    done_template = "students/import_done.html"

    def done_context(self, saved):
        rows = [[student.roll_number, student.user.name, password] for student, password in saved]
        return {"passwords_link": workbook_link(("Roll Number", "Name", "Temporary Password"), rows)}


class StudentTemplateView(TemplateDownloadView):
    definition = StudentImport


class ProfileView(StudentRequiredMixin, FormView):
    form_class = ContactForm
    template_name = "students/profile.html"

    @cached_property
    def student(self) -> Student:
        return student_or_404(user=self.request.user)

    def get_form_kwargs(self):
        return super().get_form_kwargs() | {"user": self.student.user, "initial": contact_details(self.student)}

    def get_context_data(self, **kwargs):
        return super().get_context_data(student=self.student, **kwargs)

    def form_valid(self, form):
        update_student(self.student, form.cleaned_data)
        messages.success(self.request, "Contact details saved.")
        return redirect("profile")
