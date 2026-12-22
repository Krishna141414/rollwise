from django.urls import path

from . import views

urlpatterns = [
    path("manage/", views.AdminDashboardView.as_view(), name="admin_dashboard"),
    path("me/", views.StudentDashboardView.as_view(), name="student_dashboard"),
    path("styleguide/", views.styleguide, name="styleguide"),
]
