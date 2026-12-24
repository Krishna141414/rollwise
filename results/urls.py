from django.urls import path

from . import views

urlpatterns = [
    path("manage/results/", views.ResultListView.as_view(), name="results"),
    path("manage/results/semesters/", views.SemesterView.as_view(), name="result_semesters"),
    path("manage/results/import/", views.ResultImportView.as_view(), name="result_import"),
    path("manage/results/import/template/", views.ResultTemplateView.as_view(), name="result_template"),
    path("manage/results/grades/", views.GradeRulesView.as_view(), name="grade_rules"),
    path("manage/results/students/<int:pk>/", views.StudentResultsView.as_view(), name="result_student"),
    path("manage/results/<int:pk>/", views.ResultEditView.as_view(), name="result_edit"),
    path("me/results/", views.MyResultsView.as_view(), name="my_results"),
]
