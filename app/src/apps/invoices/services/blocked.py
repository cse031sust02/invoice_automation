"""Actions on an invoice that can't be registered: check again, correct, discard.

None of them skips a check. Check again reruns all 8; Correct hands the invoice to the fix
screen, whose save reruns all 8; Discard only ever stops an invoice from being registered.
"""

from apps.invoices.models import Invoice, Status
from apps.invoices.services.checking import check_invoice
from apps.invoices.services.status import set_status


class NotBlocked(ValueError):
    pass


def _require_blocked(invoice: Invoice) -> None:
    invoice.refresh_from_db()
    if invoice.status != Status.CANNOT_REGISTER:
        raise NotBlocked(f"This invoice is {invoice.get_status_display()}, not Can’t register.")


def _duplicate_check(invoice: Invoice):
    return invoice.checks.filter(number=8, passed=False).first()


def check_again(invoice: Invoice, actor: str) -> str:
    """Rerun every check with the accounting system's current partners and invoices."""
    _require_blocked(invoice)
    return check_invoice(invoice, actor=actor)


def correct(invoice: Invoice, actor: str) -> None:
    """The AI misread something: hand the invoice to the fix screen."""
    _require_blocked(invoice)
    what = (
        "not a duplicate, correcting the values"
        if _duplicate_check(invoice)
        else ("correcting the values")
    )
    set_status(invoice, Status.NEEDS_REVIEW, actor=actor, reason=f"{actor}: {what}.")


def discard_duplicate(invoice: Invoice, actor: str) -> None:
    _require_blocked(invoice)
    check = _duplicate_check(invoice)
    if check is None:
        raise NotBlocked("This invoice is not a duplicate.")
    number = (invoice.data or {}).get("invoice_number") or invoice.original_filename
    where = check.details.get("duplicate_of", "an earlier invoice")
    set_status(
        invoice,
        Status.REJECTED,
        actor=actor,
        reason=f"Duplicate of {number} ({where}), discarded by {actor}.",
    )
