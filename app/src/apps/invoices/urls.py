from django.urls import path

from apps.invoices import views

urlpatterns = [
    path("", views.home, name="home"),
]
