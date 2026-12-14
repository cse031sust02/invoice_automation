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


def ready_invoices(batch_id: int | None = None) -> QuerySet[Invoice]:
    invoices = Invoice.objects.filter(status=Status.READY).order_by("id")
    return invoices.filter(batch_id=batch_id) if batch_id else invoices


def registration_log() -> QuerySet[Invoice]:
    """Every invoice that left the reading queue, newest change first."""
    return (
        Invoice.objects.exclude(status__in=[Status.UPLOADED, Status.READING])
        .prefetch_related("history", "attempts")
        .order_by("-updated_at", "-id")
    )
