from django.urls import path

from academics.views import RecordStatusView

from . import views

urlpatterns = [
    path("manage/questions/", views.QuestionListView.as_view(), name="question_bank"),
    path("manage/questions/add/", views.QuestionAddView.as_view(), name="question_add"),
    path("manage/questions/map/", views.CoverageMapView.as_view(), name="question_map"),
    path("manage/questions/<int:pk>/", views.QuestionEditView.as_view(), name="question_edit"),
    path("manage/questions/<int:pk>/status/", RecordStatusView.as_view(kind=views.QUESTION), name="question_status"),
    path("manage/questions/<int:pk>/delete/", views.QuestionDeleteView.as_view(), name="question_delete"),
    path("manage/papers/", views.PaperListView.as_view(), name="paper_list"),
    path("manage/papers/new/", views.PaperSubjectView.as_view(), name="paper_new"),
    path("manage/papers/new/<int:pk>/", views.PaperAddView.as_view(), name="paper_set"),
    path("manage/papers/<int:pk>/", views.PaperDetailView.as_view(), name="paper_detail"),
    path("manage/papers/<int:pk>/edit/", views.PaperEditView.as_view(), name="paper_edit"),
    path("manage/papers/<int:pk>/regenerate/", views.PaperRegenerateView.as_view(), name="paper_regenerate"),
    path("manage/papers/<int:pk>/approve/", views.PaperApproveView.as_view(), name="paper_approve"),
    path("manage/papers/<int:pk>/delete/", views.PaperDeleteView.as_view(), name="paper_delete"),
    path("manage/papers/<int:pk>/pdf/", views.PaperPdfView.as_view(), name="paper_pdf"),
]
