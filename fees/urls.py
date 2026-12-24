from django.urls import path

from . import views

urlpatterns = [
    path("manage/fees/", views.FeeListView.as_view(), name="fees"),
    path("manage/fees/assign/", views.AssignView.as_view(), name="fee_assign"),
    path("manage/fees/structures/", views.StructureListView.as_view(), name="fee_structures"),
    path("manage/fees/structures/add/", views.StructureAddView.as_view(), name="fee_structure_add"),
    path("manage/fees/structures/<int:pk>/", views.StructureEditView.as_view(), name="fee_structure_edit"),
    path("manage/fees/payments/", views.PaymentListView.as_view(), name="fee_payments"),
    path("manage/fees/receipts/<int:pk>/", views.ReceiptView.as_view(), name="fee_receipt"),
    path("manage/fees/<int:pk>/", views.FeeDetailView.as_view(), name="fee_detail"),
    path("manage/fees/<int:pk>/pay/", views.PayView.as_view(), name="fee_pay"),
    path("manage/fees/<int:pk>/terms/", views.TermsView.as_view(), name="fee_terms"),
    path("me/fees/", views.MyFeesView.as_view(), name="my_fees"),
    path("me/fees/receipts/<int:pk>/", views.MyReceiptView.as_view(), name="my_receipt"),
]
