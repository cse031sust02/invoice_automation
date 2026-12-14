"""Read an uploaded invoice with the LLM, normalize it and check it."""

import logging
from pathlib import Path

from django.db import transaction

from apps.invoices.models import Extraction, Invoice, Status
from apps.invoices.rules.normalize import invoice_to_data, normalize_invoice
from apps.invoices.services.checking import AccountingUnavailableForChecks, check_invoice
from apps.invoices.services.pause import clear_pause, pause_reader
from apps.invoices.services.status import set_status
from integrations.accounting import AccountingClient
from integrations.llm import Document, LLMProvider, RateLimited, TranscriptionError, get_provider
from integrations.llm.base import MIME_TYPES

log = logging.getLogger("invoices.reading")


def document_for(invoice: Invoice) -> Document:
    suffix = Path(invoice.original_filename).suffix.lower()
    with invoice.file.open("rb") as f:
        data = f.read()
    return Document(invoice.original_filename, MIME_TYPES[suffix], data)


def read_invoice(
    invoice: Invoice,
    provider: LLMProvider | None = None,
    client: AccountingClient | None = None,
) -> str:
    """UPLOADED → READING → a checked status, READ_FAILED, or back to UPLOADED."""
    set_status(invoice, Status.READING, reason="Reading the file.")

    if invoice.data is None:  # not read yet; a retry after an outage reuses the answer
        try:
            transcription = (provider or get_provider()).transcribe(document_for(invoice))
        except RateLimited as exc:
            pause = pause_reader(exc.retry_after)
            set_status(invoice, Status.UPLOADED, reason=pause.reason)
            log.warning("%s: %s (%s)", invoice.original_filename, pause.reason, exc)
            return Status.UPLOADED
        except TranscriptionError as exc:
            invoice.read_error = str(exc)
            invoice.save(update_fields=["read_error", "updated_at"])
            set_status(invoice, Status.READ_FAILED, reason=f"Could not read the file: {exc}")
            log.warning("%s: read failed: %s", invoice.original_filename, exc)
            return Status.READ_FAILED

        clear_pause()
        normalized = normalize_invoice(transcription.invoice)
        with transaction.atomic():
            Extraction.objects.create(
                invoice=invoice,
                provider=transcription.provider,
                model=transcription.model,
                raw=transcription.invoice.to_dict(),
                input_tokens=transcription.input_tokens,
                output_tokens=transcription.output_tokens,
                duration_ms=transcription.duration_ms,
            )
            invoice.data = invoice_to_data(normalized)
            invoice.invoice_number = normalized.invoice_number or ""
            invoice.read_error = ""
            invoice.save(update_fields=["data", "invoice_number", "read_error", "updated_at"])

    try:
        return check_invoice(invoice, client=client)
    except AccountingUnavailableForChecks as exc:
        set_status(
            invoice,
            Status.UPLOADED,
            reason=f"Accounting system unavailable ({exc}); will check again.",
        )
        log.warning("%s: accounting system unavailable, will retry", invoice.original_filename)
        return Status.UPLOADED


class CannotReadAgain(ValueError):
    pass


def read_again(invoice: Invoice, actor: str) -> None:
    """Put a Read failed invoice back in the queue (for example after a provider outage)."""
    if invoice.status != Status.READ_FAILED:
        raise CannotReadAgain("Only invoices that could not be read can be read again.")
    invoice.data = None
    invoice.read_error = ""
    invoice.reviews = {}
    invoice.save(update_fields=["data", "read_error", "reviews", "updated_at"])
    set_status(invoice, Status.UPLOADED, actor=actor, reason="Read again, requested by a person.")
