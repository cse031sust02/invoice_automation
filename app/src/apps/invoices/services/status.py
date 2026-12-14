"""The only way an invoice's status changes. Every change is logged."""

from django.db import transaction

from apps.invoices.models import Invoice, Status, StatusChange

_CHECKED = {Status.READY, Status.NEEDS_REVIEW, Status.CANNOT_REGISTER}

ALLOWED: dict[str, set[str]] = {
    Status.UPLOADED: {Status.READING},
    Status.READING: _CHECKED | {Status.READ_FAILED, Status.UPLOADED},
    Status.READY: _CHECKED | {Status.REGISTERED, Status.REJECTED},
    Status.NEEDS_REVIEW: _CHECKED | {Status.REGISTERED, Status.REJECTED},
    Status.CANNOT_REGISTER: _CHECKED | {Status.REGISTERED, Status.REJECTED},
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
