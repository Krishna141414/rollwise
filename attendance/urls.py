from django.urls import path

from . import views

urlpatterns = [
    path("manage/attendance/", views.SessionListView.as_view(), name="attendance"),
    path("manage/attendance/start/", views.SessionStartView.as_view(), name="session_start"),
    path("manage/attendance/daily/", views.DailyView.as_view(), name="attendance_daily"),
    path("manage/attendance/subjects/", views.SubjectListView.as_view(), name="attendance_subjects"),
    path("manage/attendance/subjects/<int:pk>/<slug:section>/", views.ClassView.as_view(), name="attendance_class"),
    path("manage/attendance/low/", views.LowAttendanceView.as_view(), name="attendance_low"),
    path("manage/attendance/import/", views.AttendanceImportView.as_view(), name="attendance_import"),
    path("manage/attendance/import/template/", views.AttendanceTemplateView.as_view(), name="attendance_template"),
    path("manage/attendance/sessions/<int:pk>/", views.SessionDetailView.as_view(), name="session_detail"),
    path("manage/attendance/sessions/<int:pk>/live/", views.SessionLiveView.as_view(), name="session_live"),
    path("manage/attendance/sessions/<int:pk>/picture/", views.SessionPictureView.as_view(), name="session_picture"),
    path("manage/attendance/sessions/<int:pk>/mode/", views.SessionModeView.as_view(), name="session_mode"),
    path("manage/attendance/sessions/<int:pk>/mark/", views.SessionMarkView.as_view(), name="session_mark"),
    path("manage/attendance/sessions/<int:pk>/close/", views.SessionCloseView.as_view(), name="session_close"),
    path("manage/attendance/faces/", views.FaceListView.as_view(), name="face_list"),
    path("manage/attendance/faces/<int:pk>/", views.FaceRegisterView.as_view(), name="face_register"),
    path("manage/attendance/faces/<int:pk>/consent/", views.ConsentGiveView.as_view(), name="consent_give"),
    path("manage/attendance/faces/<int:pk>/withdraw/", views.ConsentWithdrawView.as_view(), name="consent_withdraw"),
    path("manage/attendance/faces/<int:pk>/sample/", views.FaceSampleView.as_view(), name="face_sample"),
    path("manage/attendance/faces/<int:pk>/save/", views.FaceSaveView.as_view(), name="face_save"),
    path("me/attendance/", views.MyAttendanceView.as_view(), name="my_attendance"),
    path("me/attendance/days/", views.MyDaysView.as_view(), name="my_attendance_days"),
]
