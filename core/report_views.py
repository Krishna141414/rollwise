"""The page and the two downloads of every report."""
from urllib.parse import urlencode

from django.core.paginator import Paginator
from django.http import HttpResponse
from django.shortcuts import redirect, render
from django.urls import reverse
from django.utils import timezone
from django.utils.decorators import method_decorator
from django.views import View
from django.views.decorators.cache import never_cache

from accounts.mixins import AdminRequiredMixin

from .excel import build_report_workbook
from .report_pdf import build_report_pdf
from .reports import Report, describe_filters, screen_cells

ROWS_PER_PAGE = 25
FILES = {
    "excel": (build_report_workbook, "xlsx", "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"),
    "pdf": (build_report_pdf, "pdf", "application/pdf"),
}


@method_decorator(never_cache, name="dispatch")
class ReportView(AdminRequiredMixin, View):
    report_class: type[Report] = None

    def load(self):
        """Wrong filters give no report at all, because without them the totals would be those of everybody."""
        form = self.report_class.form_class(self.request.GET)
        return form, self.report_class(form.cleaned_data) if form.is_valid() else None

    def query(self, form) -> str:
        """The filters without the page number, for the downloads."""
        chosen = {name: self.request.GET[name] for name in form.fields if self.request.GET.get(name)}
        return f"?{urlencode(chosen)}" if chosen else ""

    def get(self, request):
        form, report = self.load()
        page = Paginator(report.rows if report else [], ROWS_PER_PAGE).get_page(request.GET.get("page"))
        name, query = self.report_class.url_name, self.query(form)
        return render(request, "core/report.html", {
            "about": self.report_class, "tab": name, "filters": form, "report": report, "page_obj": page,
            "headings": [column for column in self.report_class.columns if not column.under],
            "table": [screen_cells(self.report_class.columns, row) for row in page],
            "is_filtered": bool(query),
            "excel_url": reverse(f"{name}_excel") + query, "pdf_url": reverse(f"{name}_pdf") + query,
        })


class ReportFileView(ReportView):
    kind = ""

    def get(self, request):
        form, report = self.load()
        if not report or not report.rows:  # the page explains why there is no file
            return redirect(reverse(self.report_class.url_name) + self.query(form))
        build, ending, content_type = FILES[self.kind]
        today = timezone.localdate()
        name = f"{self.report_class.title.lower().replace(' ', '-')}-{today:%Y-%m-%d}.{ending}"
        return HttpResponse(build(report, describe_filters(form), today), content_type=content_type, headers={
            "Content-Disposition": f'attachment; filename="{name}"',
        })
