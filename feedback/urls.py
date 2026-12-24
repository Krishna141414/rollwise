from django.urls import path

from . import views

urlpatterns = [
    path("manage/feedback/", views.FeedbackListView.as_view(), name="feedback"),
    path("me/feedback/", views.MyFeedbackView.as_view(), name="my_feedback"),
]
