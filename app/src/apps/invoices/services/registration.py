"""Send confirmed invoices to the accounting system, exactly once each.

The accounting API has no idempotency key, so:
- an invoice is claimed (READY → REGISTERING) with one conditional update, and
- after a timeout we look in the accounting system before sending again.
"""

import logging
from dataclasses import dataclass
from datetime import timedelta

from django.utils import timezone

from apps.invoices.models import Invoice, RegistrationAttempt, Status, StatusChange
from apps.invoices.rules.normalize import invoice_from_data
from apps.invoices.rules.payload import build_payload
from apps.invoices.services.checking import AccountingUnavailableForChecks, check_invoice
from apps.invoices.services.status import claim_for_registration, set_status
from integrations.accounting import (
    AccountingClient,
    AccountingError,
    AccountingRejected,
    AccountingTimeout,
    AccountingUnavailable,
    ErrorCode,
    InvoicePayload,
    get_client,
)

log = logging.getLogger("invoices.registration")

Result = RegistrationAttempt.Result

CANNOT_REGISTER_CODES = {ErrorCode.DUPLICATE_INVOICE, ErrorCode.PARTNER_NOT_FOUND}

# A send still running is left alone. Longer than any client timeout: the sender died.
IN_FLIGHT_LIMIT = timedelta(minutes=2)


@dataclass(frozen=True)
class RegistrationResult:
    invoice: Invoice
    sent: bool
    status: str
    reason: str
    accounting_id: str = ""


class StopBatch(Exception):
    """Sending more would fail the same way (bad key, system down)."""


class NotAHuman(ValueError):
    pass


# --- Public API ---


def register_invoices(
    invoices: list[Invoice], actor: str, client: AccountingClient | None = None
) -> list[RegistrationResult]:
    """Register the invoices a human confirmed. Stops at the first system-wide failure."""
    if not actor or actor == StatusChange.SYSTEM:
        raise NotAHuman("Only a person can register invoices.")
    client = client or get_client()

    results: list[RegistrationResult] = []
    stopped = ""
    for invoice in invoices:
        if stopped:
            invoice.refresh_from_db()
            results.append(_result(invoice, f"Not sent: {stopped}", sent=False))
            continue
        try:
            results.append(register_invoice(invoice, actor, client))
        except StopBatch as exc:
            stopped = str(exc)
            invoice.refresh_from_db()
            results.append(_result(invoice, f"Not sent: {stopped}", sent=False))
    return results


def register_invoice(invoice: Invoice, actor: str, client: AccountingClient) -> RegistrationResult:
    invoice.refresh_from_db()
    if invoice.status == Status.REGISTERING:
        if _send_in_flight(invoice):
            return _result(invoice, "Not sent: already being registered.", sent=False)
        # An earlier send ended without an answer. Look before sending again.
        return _resolve_unknown(invoice, actor, client, payload=None, retries_left=1)
    if invoice.status != Status.READY:
        return _result(invoice, f"Not sent: the invoice is {invoice.get_status_display()}.", False)

    # The partner list and registered invoices may have changed since reading.
    try:
        status = check_invoice(invoice, client=client, actor=actor)
    except AccountingUnavailableForChecks as exc:
        raise StopBatch(_system_problem(exc.__cause__)) from exc
    if status != Status.READY:
        return _result(invoice, f"Not sent: {_last_reason(invoice)}", sent=False)

    if not claim_for_registration(invoice, actor):
        invoice.refresh_from_db()
        return _result(invoice, "Not sent: already being registered.", sent=False)

    payload = _payload_for(invoice)
    return _send(invoice, payload, actor, client, retries_left=1)


def resolve_stuck_registrations(client: AccountingClient | None = None) -> int:
    """At worker start-up: look up invoices left in REGISTERING. Never sends."""
    client = client or get_client()
    count = 0
    for invoice in Invoice.objects.filter(status=Status.REGISTERING):
        if _send_in_flight(invoice):
            continue
        count += 1
        try:
            _resolve_unknown(invoice, StatusChange.SYSTEM, client, payload=None, retries_left=0)
        except StopBatch:
            log.warning("Accounting system unavailable; %s stays Registering", invoice)
            break
    return count


# --- Sending and recovering ---


def _payload_for(invoice: Invoice) -> InvoicePayload:
    data = build_payload(invoice_from_data(invoice.data), invoice.partner_code)
    return InvoicePayload.from_json(data)


def _send(
    invoice: Invoice,
    payload: InvoicePayload,
    actor: str,
    client: AccountingClient,
    retries_left: int,
) -> RegistrationResult:
    attempt = RegistrationAttempt.objects.create(
        invoice=invoice, kind=RegistrationAttempt.Kind.SEND, actor=actor, payload=payload.to_json()
    )
    try:
        registered = client.create_invoice(payload)
    except AccountingRejected as exc:
        _finish(attempt, Result.REJECTED, error_code=exc.raw_code, error_message=exc.message)
        return _rejected(invoice, payload, actor, client, exc)
    except AccountingTimeout as exc:
        _finish(attempt, Result.UNKNOWN, error_message=str(exc))
        log.warning("%s: no answer from the accounting system; looking it up", invoice)
        return _resolve_unknown(invoice, actor, client, payload, retries_left)
    except AccountingUnavailable as exc:
        _finish(attempt, Result.UNAVAILABLE, error_message=str(exc))
        set_status(invoice, Status.READY, actor, "Not sent: the accounting system is unavailable.")
        raise StopBatch("the accounting system is unavailable.") from exc

    _finish(attempt, Result.REGISTERED, accounting_id=registered.accounting_id)
    return _registered(invoice, actor, registered.accounting_id, recovered=False)


def _rejected(
    invoice: Invoice,
    payload: InvoicePayload,
    actor: str,
    client: AccountingClient,
    exc: AccountingRejected,
) -> RegistrationResult:
    if exc.code == ErrorCode.UNAUTHORIZED:
        set_status(invoice, Status.READY, actor, "Not sent: the accounting API key was rejected.")
        raise StopBatch("the accounting API key was rejected.") from exc

    if (
        exc.code == ErrorCode.DUPLICATE_INVOICE
        and invoice.attempts.filter(result=Result.UNKNOWN).exists()
    ):
        # Our earlier send probably arrived after all. Look before calling it a duplicate.
        return _resolve_unknown(invoice, actor, client, payload, retries_left=0)

    reason = f"The accounting system refused it ({exc.raw_code}): {exc.message}"
    if exc.code in CANNOT_REGISTER_CODES:
        set_status(invoice, Status.CANNOT_REGISTER, actor, reason)
    else:
        log.error("%s: refused although all checks passed: %s", invoice, exc)
        set_status(invoice, Status.NEEDS_REVIEW, actor, reason)
    return _result(invoice, reason, sent=True)


def _resolve_unknown(
    invoice: Invoice,
    actor: str,
    client: AccountingClient,
    payload: InvoicePayload | None,
    retries_left: int,
) -> RegistrationResult:
    """The outcome of a send is unknown. Look in the accounting system before anything else."""
    payload = payload or _payload_for(invoice)
    lookup = RegistrationAttempt.objects.create(
        invoice=invoice,
        kind=RegistrationAttempt.Kind.LOOKUP,
        actor=actor,
        payload=payload.to_json(),
    )
    try:
        registered = client.list_invoices()
    except AccountingError as exc:
        _finish(lookup, Result.UNKNOWN, error_message=str(exc))
        raise StopBatch(
            "the accounting system did not answer; the outcome is unknown and will be "
            "looked up before sending again."
        ) from exc

    match = next(
        (
            r
            for r in registered
            if r.partner_code == payload.partner_code and r.invoice_number == payload.invoice_number
        ),
        None,
    )
    if match and match.total_amount == payload.total_amount:
        _finish(lookup, Result.RECOVERED, accounting_id=match.accounting_id)
        return _registered(invoice, actor, match.accounting_id, recovered=True)
    if match:
        _finish(lookup, Result.REJECTED, error_message="Same number, different total")
        reason = (
            f"A different invoice with number {payload.invoice_number} "
            f"({match.accounting_id}, ¥{match.total_amount:,}) is in the accounting system."
        )
        set_status(invoice, Status.NEEDS_REVIEW, actor, reason)
        return _result(invoice, reason, sent=True)

    _finish(lookup, Result.NOT_FOUND)
    if retries_left > 0:
        return _send(invoice, payload, actor, client, retries_left - 1)
    reason = "Not registered: the accounting system did not confirm it. Confirm again to retry."
    set_status(invoice, Status.READY, actor, reason)
    return _result(invoice, reason, sent=True)


# --- Helpers ---


def _registered(
    invoice: Invoice, actor: str, accounting_id: str, recovered: bool
) -> RegistrationResult:
    invoice.accounting_id = accounting_id
    invoice.save(update_fields=["accounting_id", "updated_at"])
    reason = f"Registered as {accounting_id}"
    if recovered:
        reason += " (confirmed by lookup after no answer)"
    set_status(invoice, Status.REGISTERED, actor, reason + ".")
    log.info("%s: %s", invoice.original_filename, reason)
    return _result(invoice, reason + ".", sent=True, accounting_id=accounting_id)


def _finish(attempt: RegistrationAttempt, result: str, **fields) -> None:
    attempt.result = result
    attempt.finished_at = timezone.now()
    for name, value in fields.items():
        setattr(attempt, name, value or "")
    attempt.save()


def _result(
    invoice: Invoice, reason: str, sent: bool, accounting_id: str = ""
) -> RegistrationResult:
    return RegistrationResult(invoice, sent, invoice.status, reason, accounting_id)


def _send_in_flight(invoice: Invoice) -> bool:
    """Claimed or sending right now (by another request or process), and not stale."""
    if timezone.now() - invoice.updated_at > IN_FLIGHT_LIMIT:
        return False
    latest = invoice.attempts.order_by("-id").first()
    return latest is None or latest.finished_at is None


def _last_reason(invoice: Invoice) -> str:
    change = invoice.history.order_by("-id").first()
    return change.reason if change else ""


def _system_problem(cause: BaseException | None) -> str:
    if isinstance(cause, AccountingRejected) and cause.code == ErrorCode.UNAUTHORIZED:
        return "the accounting API key was rejected."
    return "the accounting system is unavailable."
