from django.urls import path

from . import views

urlpatterns = [
    path("manage/students/", views.StudentListView.as_view(), name="student_list"),
    path("manage/students/add/", views.StudentAddView.as_view(), name="student_add"),
    path("manage/students/import/", views.StudentImportView.as_view(), name="student_import"),
    path("manage/students/import/template/", views.StudentTemplateView.as_view(), name="student_template"),
    path("manage/students/<int:pk>/", views.StudentDetailView.as_view(), name="student_detail"),
    path("manage/students/<int:pk>/edit/", views.StudentEditView.as_view(), name="student_edit"),
    path("manage/students/<int:pk>/status/", views.StudentStatusView.as_view(), name="student_status"),
    path("manage/students/<int:pk>/reset-password/", views.ResetPasswordView.as_view(), name="student_password"),
    path("me/profile/", views.ProfileView.as_view(), name="profile"),
]
