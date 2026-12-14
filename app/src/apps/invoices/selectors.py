from dataclasses import dataclass
from datetime import datetime, timedelta

from django.db import connection
from django.db.models import Count, Prefetch, QuerySet
from django.utils import timezone

from apps.invoices.models import Invoice, Status, StatusChange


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


# --- Screens ---


@dataclass(frozen=True)
class InvoiceRow:
    """One invoice as the screens show it."""

    invoice: Invoice
    invoice_number: str
    supplier: str
    amount: int | None
    reason: str

    @property
    def id(self) -> int:
        return self.invoice.pk

    @property
    def status(self) -> str:
        return self.invoice.status


def _latest_reason(invoice: Invoice) -> str:
    history = getattr(invoice, "latest_history", None)
    if history is None:
        history = list(invoice.history.order_by("-id")[:1])
    return history[0].reason if history else ""


def to_row(invoice: Invoice) -> InvoiceRow:
    data = invoice.data or {}
    return InvoiceRow(
        invoice=invoice,
        invoice_number=data.get("invoice_number") or invoice.invoice_number or "",
        supplier=data.get("supplier_name") or "",
        amount=data.get("total"),
        reason=_latest_reason(invoice),
    )


def _with_latest_history(invoices: QuerySet[Invoice]) -> QuerySet[Invoice]:
    return invoices.prefetch_related(
        Prefetch(
            "history",
            queryset=StatusChange.objects.order_by("-id"),
            to_attr="latest_history",
        )
    )


def status_counts() -> dict[str, int]:
    rows = Invoice.objects.values("status").annotate(n=Count("id"))
    counts = {status: 0 for status in Status.values}
    counts.update({row["status"]: row["n"] for row in rows})
    return counts


def invoice_rows(status: str | None = None) -> list[InvoiceRow]:
    invoices = Invoice.objects.order_by("-id")
    if status in Status.values:
        invoices = invoices.filter(status=status)
    return [to_row(i) for i in _with_latest_history(invoices)]


def batch_rows(batch_id: int) -> list[InvoiceRow]:
    invoices = Invoice.objects.filter(batch_id=batch_id).order_by("id")
    return [to_row(i) for i in _with_latest_history(invoices)]


def invoice_detail(pk: int) -> Invoice:
    return Invoice.objects.prefetch_related("checks", "history", "attempts", "extractions").get(
        pk=pk
    )


WAITING_TO_START_AFTER = timedelta(seconds=15)


def _reading_started(row: InvoiceRow) -> datetime | None:
    """When the latest READING began, from the newest-first history."""
    history = getattr(row.invoice, "latest_history", [])
    return next((h.created_at for h in history if h.to_status == Status.READING), None)


def _reading_seconds(row: InvoiceRow) -> float | None:
    """How long a finished invoice took from READING to its result."""
    history = getattr(row.invoice, "latest_history", [])
    for newer, older in zip(history, history[1:], strict=False):
        if older.to_status == Status.READING and newer.from_status == Status.READING:
            return (newer.created_at - older.created_at).total_seconds()
    return None


def queue_positions() -> dict[int, int]:
    """Reading order of every waiting invoice: the worker takes the oldest first."""
    waiting = Invoice.objects.filter(status=Status.UPLOADED).order_by("id")
    return {pk: n for n, pk in enumerate(waiting.values_list("pk", flat=True), start=1)}


def batch_progress(batch_id: int, now: datetime | None = None) -> dict:
    now = now or timezone.now()
    rows = batch_rows(batch_id)
    statuses = [r.status for r in rows]
    busy = {Status.UPLOADED, Status.READING}
    counts = {
        "ready": statuses.count(Status.READY),
        "needs_review": statuses.count(Status.NEEDS_REVIEW),
        "cannot_register": statuses.count(Status.CANNOT_REGISTER),
        "read_failed": statuses.count(Status.READ_FAILED),
        "registered": statuses.count(Status.REGISTERED),
    }
    positions = queue_positions()

    current = None
    reading = next((r for r in rows if r.status == Status.READING), None)
    if reading:
        started = _reading_started(reading) or now
        current = {
            "id": reading.id,
            "filename": reading.invoice.original_filename,
            "stage": "checking" if reading.invoice.data else "reading",
            "seconds": max(0, int((now - started).total_seconds())),
        }

    durations = [d for r in rows if r.status not in busy and (d := _reading_seconds(r)) is not None]
    avg = sum(durations) / len(durations) if durations else None
    left = sum(1 for s in statuses if s in busy)
    eta = None
    if avg is not None and left:
        eta = max(0, round(avg * left - (current["seconds"] if current else 0)))

    from apps.invoices.services.pause import active_pause

    pause = active_pause(now) if Status.UPLOADED in statuses else None
    waiting_to_start = False
    if (
        pause is None
        and Status.UPLOADED in statuses
        and not Invoice.objects.filter(status=Status.READING).exists()
    ):
        last_change = (
            StatusChange.objects.order_by("-created_at")
            .values_list("created_at", flat=True)
            .first()
        )
        batch_created = Invoice.objects.filter(batch_id=batch_id).order_by("created_at").first()
        latest = max(t for t in (last_change, batch_created and batch_created.created_at) if t)
        waiting_to_start = now - latest > WAITING_TO_START_AFTER

    return {
        "id": batch_id,
        "total": len(rows),
        "done": sum(1 for s in statuses if s not in busy),
        "counts": counts,
        "current": current,
        "avg_seconds": round(avg) if avg is not None else None,
        "eta_seconds": eta,
        "waiting_to_start": waiting_to_start,
        "paused_until": pause.paused_until if pause else None,
        "pause_reason": pause.reason if pause else "",
        "invoices": rows,
        "positions": positions,
    }
