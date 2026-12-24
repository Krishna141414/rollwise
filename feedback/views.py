from django.contrib import messages
from django.db.models import Q
from django.shortcuts import redirect
from django.views.generic import FormView, ListView

from accounts.mixins import AdminRequiredMixin, StudentRequiredMixin

from .forms import FeedbackFilterForm, FeedbackForm
from .models import CollegeFeedback
from .services import NEWEST_FIRST, rating_summary, with_latest


class FeedbackListView(AdminRequiredMixin, ListView):
    template_name = "feedback/list.html"
    paginate_by = 25

    def get_queryset(self):
        self.filters = FeedbackFilterForm(self.request.GET)
        self.filters.is_valid()  # a filter that makes no sense is left out
        chosen, found = self.filters.cleaned_data, with_latest()
        if text := chosen.get("q"):
            found = found.filter(
                Q(feedback_text__icontains=text) | Q(student__user__name__icontains=text)
                | Q(student__roll_number__icontains=text)
            )
        if chosen.get("rating"):
            found = found.filter(rating=chosen["rating"])
        if chosen.get("comment"):
            found = found.exclude(feedback_text="")
        return found.select_related("student__user", "student__course").order_by(*NEWEST_FIRST)

    def get_context_data(self, **kwargs):
        context = super().get_context_data(
            filters=self.filters, is_filtered=any(self.filters.cleaned_data.values()), summary=rating_summary(), **kwargs
        )
        for entry in context["page_obj"]:
            entry.is_latest = entry.pk == entry.latest
        return context


class MyFeedbackView(StudentRequiredMixin, FormView):
    form_class = FeedbackForm
    template_name = "feedback/mine.html"

    def get_context_data(self, **kwargs):
        own = self.request.user.student.feedback.order_by(*NEWEST_FIRST)
        return super().get_context_data(own=own, **kwargs)

    def form_valid(self, form):
        CollegeFeedback.objects.create(student=self.request.user.student, **form.cleaned_data)
        messages.success(self.request, "Feedback sent. Thank you.")
        return redirect("my_feedback")
