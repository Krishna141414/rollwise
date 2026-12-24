from django.urls import include, path

urlpatterns = [
    path("", include("accounts.urls")),
    path("", include("core.urls")),
    path("", include("academics.urls")),
    path("", include("students.urls")),
    path("", include("attendance.urls")),
    path("", include("fees.urls")),
    path("", include("papers.urls")),
    path("", include("results.urls")),
    path("", include("feedback.urls")),
]

handler500 = "core.views.server_error"
