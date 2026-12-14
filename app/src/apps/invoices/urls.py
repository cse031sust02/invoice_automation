from django.contrib.auth import views as auth_views
from django.urls import path

from apps.invoices import views

urlpatterns = [
    path("login/", auth_views.LoginView.as_view(), name="login"),
    path("logout/", auth_views.LogoutView.as_view(), name="logout"),
    path("", views.invoice_list, name="invoice-list"),
    path("upload/", views.upload, name="upload"),
    path("batches/<int:pk>/", views.batch_progress, name="batch-progress"),
    path("batches/<int:pk>/confirm/", views.batch_confirm, name="batch-confirm"),
    path("batches/<int:pk>/register/", views.batch_register, name="batch-register"),
    path("invoices/<int:pk>/", views.invoice_detail, name="invoice-detail"),
    path("invoices/<int:pk>/file/", views.invoice_file, name="invoice-file"),
    path("invoices/<int:pk>/reject/", views.invoice_reject, name="invoice-reject"),
    path("invoices/<int:pk>/retry/", views.invoice_read_again, name="invoice-read-again"),
]
