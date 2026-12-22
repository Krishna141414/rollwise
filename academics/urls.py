from django.urls import include, path

from . import views


def record_urls(kind: views.Kind) -> list:
    return [
        path("add/", views.RecordAddView.as_view(kind=kind), name=f"{kind.noun}_add"),
        path("<int:pk>/", views.RecordEditView.as_view(kind=kind), name=f"{kind.noun}_edit"),
        path("<int:pk>/status/", views.RecordStatusView.as_view(kind=kind), name=f"{kind.noun}_status"),
    ]


urlpatterns = [
    path("manage/academics/", views.DepartmentListView.as_view(), name="academics"),
    path("manage/academics/departments/", include(record_urls(views.DEPARTMENT))),
    path("manage/academics/courses/", views.CourseListView.as_view(), name="course_list"),
    path("manage/academics/courses/", include(record_urls(views.COURSE))),
    path("manage/academics/subjects/", views.SubjectListView.as_view(), name="subject_list"),
    path("manage/academics/subjects/", include(record_urls(views.SUBJECT))),
]
