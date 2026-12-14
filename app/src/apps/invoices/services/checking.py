"""Run the checks on an invoice's current data and set its status."""

import logging

from django.db import transaction
from django.db.models import Q

from apps.invoices.models import CheckResult, Invoice, Status
from apps.invoices.rules.checks import KnownInvoice, decide_status, run_checks
from apps.invoices.rules.normalize import invoice_from_data
from apps.invoices.rules.partners import PartnerRecord
from apps.invoices.services.status import set_status
from integrations.accounting import AccountingClient, AccountingError, get_client

log = logging.getLogger("invoices.checking")

# Our invoices that count as "already there" for the duplicate check.
_HELD = [Status.READY, Status.NEEDS_REVIEW, Status.REGISTERED]


class AccountingUnavailableForChecks(Exception):
    """The partner list or registered invoices could not be loaded."""


def load_reference_data(
    client: AccountingClient,
) -> tuple[list[PartnerRecord], list[KnownInvoice]]:
    try:
        partners = client.list_partners()
        registered = client.list_invoices()
    except AccountingError as exc:
        raise AccountingUnavailableForChecks(str(exc)) from exc
    records = [PartnerRecord(p.code, p.name, p.aliases, p.registration_no) for p in partners]
    known = [
        KnownInvoice(
            r.partner_code,
            r.invoice_number,
            f"the accounting system ({r.accounting_id})",
            accounting_id=r.accounting_id,
        )
        for r in registered
    ]
    return records, known


def known_with_us(invoice: Invoice) -> list[KnownInvoice]:
    """Registered invoices, and Ready / Needs review ones uploaded before this one."""
    others = (
        Invoice.objects.filter(status__in=_HELD)
        .filter(Q(pk__lt=invoice.pk) | Q(status=Status.REGISTERED))
        .exclude(pk=invoice.pk)
        .exclude(partner_code="")
    )
    return [
        KnownInvoice(
            o.partner_code,
            o.invoice_number,
            f"{o.original_filename} (registered as {o.accounting_id})"
            if o.status == Status.REGISTERED
            else f"{o.original_filename}, uploaded earlier",
            invoice_id=o.pk,
            accounting_id=o.accounting_id,
        )
        for o in others
    ]


def check_invoice(
    invoice: Invoice, client: AccountingClient | None = None, actor: str = "system"
) -> str:
    """Run every check, store the results and set the status. Returns the new status."""
    partners, known = load_reference_data(client or get_client())
    known += known_with_us(invoice)

    outcomes = run_checks(invoice_from_data(invoice.data), partners, known, invoice.reviews)
    status, reason = decide_status(outcomes)
    supplier = outcomes[6]

    with transaction.atomic():
        invoice.checks.all().delete()
        CheckResult.objects.bulk_create(
            CheckResult(
                invoice=invoice,
                number=o.number,
                name=o.name,
                passed=o.passed,
                outcome=o.outcome,
                message=o.message,
                details=o.details,
            )
            for o in outcomes
        )
        matched = supplier.details.get("partner_code") if supplier.passed else None
        invoice.partner_code = matched or ""
        invoice.save(update_fields=["partner_code", "updated_at"])
        if status != invoice.status:
            set_status(invoice, status, actor=actor, reason=reason)
    log.info("%s → %s: %s", invoice.original_filename, status, reason)
    return status
