from django.db import connection
from django.db.models import QuerySet

from apps.invoices.models import Invoice, Status


def database_is_up() -> bool:
    try:
        with connection.cursor() as cursor:
            cursor.execute("SELECT 1")
            return cursor.fetchone() == (1,)
    except Exception:
        return False


def invoices_waiting_to_be_read() -> QuerySet[Invoice]:
    return Invoice.objects.filter(status=Status.UPLOADED).order_by("id")
