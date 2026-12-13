"""All versioned JSON routes. Register app API URLs here."""

from django.urls import path

from apps.invoices import views

urlpatterns = [
    path("health/", views.HealthView.as_view(), name="api-health"),
]
