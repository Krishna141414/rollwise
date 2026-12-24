import logging

from django.conf import settings
from django.contrib import messages
from django.db.models import Count, Exists, OuterRef, Prefetch, Q
from django.http import Http404, HttpResponseBadRequest, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.utils.decorators import method_decorator
from django.views import View
from django.views.decorators.cache import never_cache
from django.views.generic import DetailView, FormView, ListView, TemplateView

from academics.forms import SubjectFilterForm
from academics.models import Subject
from accounts.mixins import AdminRequiredMixin, StudentRequiredMixin
from core.import_views import ExcelImportView, TemplateDownloadView
from core.models import Status
from students.models import Student

from . import camera, enrolment, live
from .excel_import import AttendanceImport
from .face_engine import FaceModelsMissing
from .forms import ClassFilterForm, DayForm, FaceFilterForm, SessionForm
from .gallery import class_gallery, faces_by_subject
from .models import Attendance, AttendanceSession, FaceConsent, StudentFace
from .services import (
    AttendanceError, close_session, current_consent, current_face, give_consent, mark_by_hand, start_session,
    students_of_class, withdraw_consent,
)
from .summaries import (
    CLOSED, classes_of_subjects, describe_classes, low_attendance, overall_tally, students_in_class, subject_tallies,
    summarise_day,
)

logger = logging.getLogger(__name__)

REASONS = ["No registered face", "Face not recognised", "Camera not working", "Wrong person marked", "Came late"]


def session_or_404(pk: int) -> AttendanceSession:
    return get_object_or_404(AttendanceSession.objects.select_related("subject__course"), pk=pk)


def student_or_404(pk) -> Student:
    return get_object_or_404(Student.objects.select_related("user", "course"), pk=pk)


# ---------- Camera pictures ----------


@method_decorator(never_cache, name="dispatch")
class PictureView(AdminRequiredMixin, View):
    """Takes one JPEG as the raw request body, so Django never writes it to a temporary file."""

    def post(self, request, pk):
        if request.content_type != "image/jpeg":
            return refuse("Only JPEG pictures are accepted.", 415)
        if int(request.META.get("CONTENT_LENGTH") or 0) > camera.MAX_PICTURE_BYTES:
            return refuse("The camera picture is too large.", 413)
        if not camera.within_rate(f"{type(self).__name__}:{pk}"):
            return refuse("Too many pictures at once.", 429)
        try:
            return JsonResponse(self.look(pk, camera.read_picture(request.body)))
        except camera.BadPicture as error:
            return refuse(str(error), 400)
        except AttendanceError as error:
            return refuse(str(error), 409, stop=True)
        except Http404:
            return refuse("This page no longer exists.", 404, stop=True)
        except FaceModelsMissing as error:
            return refuse(str(error), 503, stop=True)
        except Exception:
            # Django's own error page would show the request, and the request is a photo.
            logger.exception("A camera picture could not be checked.")
            return refuse("The picture couldn't be checked. Try again, or mark by hand.", 500, stop=True)

    def look(self, pk: int, picture) -> dict:
        raise NotImplementedError


def refuse(message: str, status: int, stop: bool = False) -> JsonResponse:
    return JsonResponse({"error": message, "stop": stop}, status=status)


class SessionPictureView(PictureView):
    def look(self, pk, picture):
        session = get_object_or_404(AttendanceSession.objects.select_related("subject"), pk=pk)
        if session.status != AttendanceSession.State.OPEN:
            raise AttendanceError("This session is closed.")
        return live.process_picture(session, picture)


class FaceSampleView(PictureView):
    def look(self, pk, picture):
        student = student_or_404(pk)
        answer = enrolment.take_sample(student, picture, by=self.request.user, start="start" in self.request.GET)
        if answer["done"]:
            messages.success(self.request, "Face registered.")
        return answer


# ---------- Sessions ----------


class SessionListView(AdminRequiredMixin, ListView):
    template_name = "attendance/sessions.html"
    paginate_by = 25

    def get_queryset(self):
        return (
            AttendanceSession.objects.select_related("subject__course")
            .annotate(
                marked=Count("attendance"),
                present=Count("attendance", filter=Q(attendance__attendance_status=Attendance.Mark.PRESENT)),
                is_open=Q(status=AttendanceSession.State.OPEN),
            )
            .order_by("-is_open", "-session_date", "-start_time", "-pk")
        )


class SessionStartView(AdminRequiredMixin, FormView):
    form_class = SessionForm
    template_name = "attendance/session_start.html"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        return context | {"class_faces": faces_by_subject(context["form"].fields["subject"].queryset)}

    def form_valid(self, form):
        chosen = form.cleaned_data
        try:
            session, created = start_session(
                chosen["subject"], chosen["section"], require_liveness=chosen["mode"] == "one", by=self.request.user
            )
        except AttendanceError as error:
            form.add_error("section", str(error))
            return self.form_invalid(form)
        if not created:
            messages.info(self.request, "This class already has an open session, so you are back in it.")
        return redirect("session_live", pk=session.pk)


class SessionDetailView(AdminRequiredMixin, DetailView):
    queryset = AttendanceSession.objects.select_related("subject__course")
    template_name = "attendance/session_detail.html"
    context_object_name = "session"

    def get_context_data(self, **kwargs):
        marks = {mark.student_id: mark for mark in self.object.attendance.all()}
        listed = Q(pk__in=marks)
        if self.object.status == AttendanceSession.State.OPEN:
            listed |= Q(pk__in=students_of_class(self.object.subject, self.object.section))
        students = Student.objects.filter(listed).select_related("user").order_by("roll_number")
        rows = [{"student": student, "mark": marks.get(student.pk)} for student in students]
        present = sum(mark.attendance_status == Attendance.Mark.PRESENT for mark in marks.values())
        return super().get_context_data(
            rows=rows, present=present, unmarked=len(rows) - len(marks), reasons=REASONS, **kwargs
        )


class SessionLiveView(AdminRequiredMixin, View):
    def get(self, request, pk):
        session = session_or_404(pk)
        if session.status != AttendanceSession.State.OPEN:
            return redirect("session_detail", pk=pk)
        gallery = class_gallery(session)
        registered = set(gallery.owner_ids)
        students = students_of_class(session.subject, session.section).select_related("user").order_by("roll_number")
        marks = session.attendance.order_by("-recorded_date")
        context = {
            "session": session,
            "with_face": [student for student in students if student.pk in registered],
            "without_face": [student for student in students if student.pk not in registered],
            "unreadable": gallery.unreadable,
            "counts": live.count_marks(session),
            "reasons": REASONS,
            "demo": settings.DEMO_MODE,
            "so_far": {
                "marked": [live.describe_mark(mark) for mark in marks],
                "strangers": live.strangers_seen(session),
                "refused": live.refused_checks(session),
                "needed": settings.FACE_MATCH_THRESHOLD,
            },
        }
        return render(request, "attendance/live.html", context)


class SessionModeView(AdminRequiredMixin, View):
    def post(self, request, pk):
        mode = request.POST.get("mode")
        if mode not in dict(SessionForm.MODES):
            return HttpResponseBadRequest("Unknown mode.")
        # Only while it is open, because a closed session has to keep how it was taken.
        AttendanceSession.objects.filter(pk=pk, status=AttendanceSession.State.OPEN).update(
            require_liveness=mode == "one"
        )
        return redirect("session_live", pk=pk)


class SessionMarkView(AdminRequiredMixin, View):
    def post(self, request, pk):
        session = session_or_404(pk)
        student_id = request.POST.get("student", "")
        student = student_or_404(student_id if student_id.isdecimal() else None)
        wants_json = request.headers.get("Accept") == "application/json"
        try:
            mark = mark_by_hand(
                session, student, request.POST.get("status", ""), request.POST.get("reason", ""), by=request.user
            )
        except AttendanceError as error:
            if wants_json:
                return refuse(str(error), 409)
            messages.error(request, str(error))
            return redirect("session_detail", pk=pk)
        if wants_json:
            return JsonResponse({"marked": [live.describe_mark(mark)], "counts": live.count_marks(session)})
        messages.success(request, f"{student.user.name} marked {mark.attendance_status.lower()}.")
        return redirect("session_detail", pk=pk)


class SessionCloseView(AdminRequiredMixin, View):
    def post(self, request, pk):
        try:
            absent = close_session(session_or_404(pk))
        except AttendanceError as error:
            messages.error(request, str(error))
        else:
            students = "1 student" if absent == 1 else f"{absent or 'No'} students"
            messages.success(request, f"Session closed. {students} marked absent.")
        return redirect("session_detail", pk=pk)


# ---------- Daily, by subject and low attendance ----------


class DailyView(AdminRequiredMixin, TemplateView):
    template_name = "attendance/daily.html"

    def get_context_data(self, **kwargs):
        form = DayForm(self.request.GET)
        day = form.cleaned_data["date"] if form.is_valid() else timezone.localdate()
        found = summarise_day(day)
        days = AttendanceSession.objects.values_list("session_date", flat=True)
        return super().get_context_data(
            form=DayForm(initial={"date": day}), day=day, sessions=found.sessions, closed=found.closed, total=found.total,
            previous_day=days.filter(session_date__lt=day).order_by("-session_date").first(),
            next_day=days.filter(session_date__gt=day).order_by("session_date").first(),
            **kwargs,
        )


class SubjectListView(AdminRequiredMixin, ListView):
    template_name = "attendance/subjects.html"
    paginate_by = 25

    def get_queryset(self):
        self.filters = SubjectFilterForm(self.request.GET)
        self.filters.is_valid()  # a filter that makes no sense is left out
        chosen = {name: value for name, value in self.filters.cleaned_data.items() if value}
        text = chosen.pop("q", "")
        subjects = Subject.objects.filter(**chosen)
        if text:
            subjects = subjects.filter(Q(subject_name__icontains=text) | Q(subject_code__icontains=text))
        return classes_of_subjects(subjects)

    def get_context_data(self, **kwargs):
        context = super().get_context_data(
            filters=self.filters, is_filtered=any(self.filters.cleaned_data.values()), **kwargs
        )
        context["page_obj"].object_list = describe_classes(context["page_obj"].object_list)
        return context


class ClassView(AdminRequiredMixin, ListView):
    template_name = "attendance/class.html"
    paginate_by = 25

    def get_queryset(self):
        self.subject = get_object_or_404(Subject.objects.select_related("course"), pk=self.kwargs["pk"])
        students = students_in_class(self.subject, self.kwargs["section"])
        if not students:
            raise Http404
        return students

    def get_context_data(self, **kwargs):
        return super().get_context_data(
            subject=self.subject, section=self.kwargs["section"], limit=settings.LOW_ATTENDANCE_PERCENT,
            low=sum(student.tally.is_low for student in self.object_list), **kwargs,
        )


class LowAttendanceView(AdminRequiredMixin, ListView):
    template_name = "attendance/low.html"
    paginate_by = 25

    def get_queryset(self):
        self.filters = ClassFilterForm(self.request.GET)
        self.filters.is_valid()  # a filter that makes no sense is left out
        chosen = {name: value for name, value in self.filters.cleaned_data.items() if value}
        text = chosen.pop("q", "")
        students = Student.objects.filter(**chosen)
        if text:
            students = students.filter(Q(user__name__icontains=text) | Q(roll_number__icontains=text))
        return low_attendance(students)

    def get_context_data(self, **kwargs):
        return super().get_context_data(
            filters=self.filters, is_filtered=any(self.filters.cleaned_data.values()),
            limit=settings.LOW_ATTENDANCE_PERCENT, **kwargs,
        )


# ---------- The student's own pages ----------


class MyAttendanceView(StudentRequiredMixin, TemplateView):
    template_name = "attendance/mine.html"

    def get_context_data(self, **kwargs):
        student = self.request.user.student
        return super().get_context_data(
            student=student, overall=overall_tally(student), subjects=subject_tallies(student),
            face=current_face(student), limit=settings.LOW_ATTENDANCE_PERCENT, **kwargs,
        )


class MyDaysView(StudentRequiredMixin, ListView):
    template_name = "attendance/my_days.html"
    paginate_by = 25

    def get_queryset(self):
        return (
            self.request.user.student.attendance.filter(CLOSED).select_related("session__subject")
            .order_by("-session__session_date", "-session__start_time", "-session")
        )


# ---------- Excel ----------


class AttendanceImportView(ExcelImportView):
    definition = AttendanceImport
    upload_template = "attendance/import_upload.html"
    done_template = "attendance/import_done.html"


class AttendanceTemplateView(TemplateDownloadView):
    definition = AttendanceImport


# ---------- Registered faces ----------


class FaceListView(AdminRequiredMixin, ListView):
    template_name = "attendance/faces.html"
    paginate_by = 25

    def get_queryset(self):
        self.filters = FaceFilterForm(self.request.GET)
        self.filters.is_valid()  # a filter that makes no sense is left out
        chosen = {name: value for name, value in self.filters.cleaned_data.items() if value}
        faces = StudentFace.objects.filter(status=Status.ACTIVE)
        students = (
            Student.objects.filter(status=Status.ACTIVE)
            .select_related("user", "course")
            .prefetch_related(
                Prefetch("faces", faces, to_attr="active_faces"),
                Prefetch("face_consents", FaceConsent.objects.filter(withdrawn_date=None), to_attr="consents"),
            )
            .order_by("roll_number")
        )
        text = chosen.pop("q", "")
        if text:
            students = students.filter(Q(user__name__icontains=text) | Q(roll_number__icontains=text))
        status = chosen.pop("status", "")
        if status:
            has_face = Exists(faces.filter(student=OuterRef("pk")))
            students = students.filter(has_face if status == "yes" else ~has_face)
        return students.filter(**chosen)

    def get_context_data(self, **kwargs):
        return super().get_context_data(
            filters=self.filters, is_filtered=any(self.filters.cleaned_data.values()), **kwargs
        )


class FaceRegisterView(AdminRequiredMixin, DetailView):
    queryset = Student.objects.select_related("user", "course")
    template_name = "attendance/face_register.html"

    def get_context_data(self, **kwargs):
        steps = ["Straight", "Left", "Right", "Straight", "Straight"]
        face = current_face(self.object)
        return super().get_context_data(
            consent=current_consent(self.object), face=face, steps=steps, step=len(steps) + 1 if face else 1, **kwargs
        )


class ConsentGiveView(AdminRequiredMixin, View):
    def post(self, request, pk):
        student = student_or_404(pk)
        if student.status != Status.ACTIVE:
            messages.error(request, "This student is inactive. Activate them first.")
        elif "agreed" not in request.POST:
            messages.error(request, "Tick the box once the student has agreed.")
        else:
            give_consent(student, by=request.user)
            messages.success(request, "Consent recorded.")
        return redirect("face_register", pk=pk)


class ConsentWithdrawView(AdminRequiredMixin, View):
    def post(self, request, pk):
        withdraw_consent(student_or_404(pk), by=request.user)
        messages.success(request, "Consent withdrawn. The face data is deleted.")
        return redirect("face_register", pk=pk)


class FaceSaveView(AdminRequiredMixin, View):
    def post(self, request, pk):
        try:
            enrolment.save_anyway(student_or_404(pk), by=request.user)
        except AttendanceError as error:
            messages.error(request, str(error))
        else:
            messages.success(request, "Face registered.")
        return redirect("face_register", pk=pk)
