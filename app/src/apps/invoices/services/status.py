"""The only way an invoice's status changes. Every change is logged."""

from django.db import transaction
from django.utils import timezone

from apps.invoices.models import Invoice, Status, StatusChange

_CHECKED = {Status.READY, Status.NEEDS_REVIEW, Status.CANNOT_REGISTER}

ALLOWED: dict[str, set[str]] = {
    Status.UPLOADED: {Status.READING},
    Status.READING: _CHECKED | {Status.READ_FAILED, Status.UPLOADED},
    Status.READY: _CHECKED | {Status.REGISTERING, Status.REJECTED},
    Status.NEEDS_REVIEW: _CHECKED | {Status.REJECTED},
    Status.CANNOT_REGISTER: _CHECKED | {Status.REJECTED},
    Status.REGISTERING: _CHECKED | {Status.REGISTERED},
    Status.READ_FAILED: {Status.UPLOADED, Status.REJECTED},
    Status.REGISTERED: set(),
    Status.REJECTED: set(),
}


class InvalidTransition(Exception):
    pass


def set_status(
    invoice: Invoice, to: str, actor: str = StatusChange.SYSTEM, reason: str = ""
) -> StatusChange:
    if to not in ALLOWED[invoice.status]:
        raise InvalidTransition(f"{invoice.original_filename}: {invoice.status} → {to} not allowed")
    with transaction.atomic():
        change = StatusChange.objects.create(
            invoice=invoice, from_status=invoice.status, to_status=to, actor=actor, reason=reason
        )
        invoice.status = to
        invoice.save(update_fields=["status", "updated_at"])
    return change


def claim_for_registration(invoice: Invoice, actor: str) -> bool:
    """READY → REGISTERING only if it is still READY. Returns False if someone else got it."""
    with transaction.atomic():
        claimed = Invoice.objects.filter(pk=invoice.pk, status=Status.READY).update(
            status=Status.REGISTERING, updated_at=timezone.now()
        )
        if not claimed:
            return False
        StatusChange.objects.create(
            invoice=invoice,
            from_status=Status.READY,
            to_status=Status.REGISTERING,
            actor=actor,
            reason="Sending to the accounting system.",
        )
    invoice.status = Status.REGISTERING
    return True
