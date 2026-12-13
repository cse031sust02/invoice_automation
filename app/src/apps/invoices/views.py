from django.shortcuts import render
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.invoices import selectors


def home(request):
    return render(request, "invoices/home.html")


class HealthView(APIView):
    authentication_classes = []
    permission_classes = []

    def get(self, request):
        db_ok = selectors.database_is_up()
        body = {"status": "ok" if db_ok else "error", "database": "ok" if db_ok else "error"}
        return Response(body, status=200 if db_ok else 503)
