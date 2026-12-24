from django.urls import path

from attendance.reports import AttendanceReport
from fees.reports import CollectionReport, PendingReport
from results.reports import ResultReport

from . import views
from .report_views import FILES, ReportFileView, ReportView


def report_urls(report_class, route: str) -> list:
    name = report_class.url_name
    return [
        path(route, ReportView.as_view(report_class=report_class), name=name),
        *(
            path(f"{route}{kind}/", ReportFileView.as_view(report_class=report_class, kind=kind), name=f"{name}_{kind}")
            for kind in FILES
        ),
    ]


urlpatterns = [
    path("manage/", views.AdminDashboardView.as_view(), name="admin_dashboard"),
    path("me/", views.StudentDashboardView.as_view(), name="student_dashboard"),
    *report_urls(AttendanceReport, "manage/reports/"),
    *report_urls(CollectionReport, "manage/reports/collection/"),
    *report_urls(PendingReport, "manage/reports/pending/"),
    *report_urls(ResultReport, "manage/reports/results/"),
    path("manage/reports/audit-log/", views.AuditLogView.as_view(), name="audit_log"),
    path("manage/how-it-works/", views.FaceStepsView.as_view(), name="how_it_works"),
    path("manage/how-it-works/question-paper/", views.PaperStepsView.as_view(), name="how_it_works_paper"),
    path("manage/how-it-works/face-accuracy/", views.FaceAccuracyView.as_view(), name="how_it_works_accuracy"),
    path("styleguide/", views.StyleguideView.as_view(), name="styleguide"),
]
