from django.shortcuts import render
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.invoices.services.system import system_status


def home(request):
    return render(request, "invoices/home.html")


class HealthView(APIView):
    authentication_classes = []
    permission_classes = []

    def get(self, request):
        body = system_status()
        return Response(body, status=200 if body["status"] == "ok" else 503)
