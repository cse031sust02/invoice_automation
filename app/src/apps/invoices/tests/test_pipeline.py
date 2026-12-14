"""TASK-006c: intake → reading → checks → status, the worker and process_folder."""

import io
from datetime import date
from pathlib import Path

import pytest
from django.core.management import call_command

from apps.invoices.models import Extraction, Invoice, Status
from apps.invoices.services.intake import UnsupportedFile, create_batch
from apps.invoices.services.reading import read_invoice
from integrations.accounting import AccountingClient, InvoiceLine, InvoicePayload
from integrations.llm import TranscriptionError

pytestmark = pytest.mark.django_db

SAMPLES_DIR = Path(__file__).resolve().parents[4] / "samples" / "invoices"

EXPECTED = {
    "invoice_01.pdf": Status.READY,
    "invoice_02.pdf": Status.READY,
    "invoice_03.pdf": Status.READY,
    "invoice_04.jpg": Status.READY,
    "invoice_05.jpg": Status.READY,
    "invoice_06.jpg": Status.READY,
    "invoice_07.jpg": Status.CANNOT_REGISTER,
    "invoice_08.jpg": Status.NEEDS_REVIEW,
    "invoice_09.pdf": Status.NEEDS_REVIEW,
    "invoice_10.jpg": Status.CANNOT_REGISTER,
    "invoice_11.jpg": Status.READY,
    "invoice_12.jpg": Status.READY,
}


@pytest.fixture(autouse=True)
def _setup(settings, tmp_path, accounting_api_url):
    settings.MEDIA_ROOT = tmp_path
    settings.LLM_PROVIDER = "replay"
    settings.ACCOUNTING_API_URL = accounting_api_url


def sample(name: str) -> tuple[str, bytes]:
    return name, (SAMPLES_DIR / name).read_bytes()


def statuses() -> dict[str, str]:
    return dict(Invoice.objects.values_list("original_filename", "status"))


# --- The 12 samples ---


def test_process_folder_gives_expected_statuses():
    out = io.StringIO()
    call_command("process_folder", str(SAMPLES_DIR), stdout=out)
    assert statuses() == EXPECTED
    assert "2 CANNOT_REGISTER, 2 NEEDS_REVIEW, 8 READY" in out.getvalue()


def test_reasons_are_logged():
    call_command("process_folder", str(SAMPLES_DIR), stdout=io.StringIO())
    reasons = {
        i.original_filename: i.history.order_by("-id").first().reason for i in Invoice.objects.all()
    }
    assert "already in invoice_01.pdf" in reasons["invoice_07.jpg"]
    assert "Handwritten change" in reasons["invoice_08.jpg"]
    assert "¥1 more" in reasons["invoice_09.pdf"]
    assert "not in the accounting system's partner list" in reasons["invoice_10.jpg"]
    assert reasons["invoice_01.pdf"] == "All checks passed."


def test_every_invoice_has_eight_check_results_and_an_extraction():
    call_command("process_folder", str(SAMPLES_DIR), stdout=io.StringIO())
    for invoice in Invoice.objects.all():
        assert invoice.checks.count() == 8
        assert invoice.extractions.count() == 1
    ready = Invoice.objects.filter(status=Status.READY)
    assert all(i.partner_code.startswith("P-") for i in ready)


def test_invoice_already_in_accounting_system_cannot_register(accounting_api_url):
    AccountingClient(accounting_api_url, "demo-key-1234").create_invoice(
        InvoicePayload(
            partner_code="P-1003",
            invoice_number="TF-2026-0115",
            issue_date=date(2026, 1, 15),
            due_date=date(2026, 2, 15),
            lines=(InvoiceLine("x", "式", 100, "T10"),),
            subtotal=100,
            tax_amount=10,
            total_amount=110,
        )
    )
    batch = create_batch([sample("invoice_03.pdf")])
    assert read_invoice(batch.invoices.get()) == Status.CANNOT_REGISTER
    assert "the accounting system (ACC-0001)" in batch.invoices.get().checks.get(number=8).message


# --- Failures ---


class FailingProvider:
    name = "failing"

    def transcribe(self, document):
        raise TranscriptionError("the model returned an empty answer")


def test_transcription_error_is_read_failed():
    invoice = create_batch([sample("invoice_01.pdf")]).invoices.get()
    assert read_invoice(invoice, provider=FailingProvider()) == Status.READ_FAILED
    invoice.refresh_from_db()
    assert invoice.read_error == "the model returned an empty answer"
    assert invoice.history.order_by("-id").first().reason.startswith("Could not read the file")


def test_accounting_outage_requeues_and_retry_reuses_the_reading(settings, accounting_api_url):
    invoice = create_batch([sample("invoice_01.pdf")]).invoices.get()
    down = AccountingClient("http://127.0.0.1:9", "k", timeout=0.5, get_retries=0)
    assert read_invoice(invoice, client=down) == Status.UPLOADED
    assert invoice.data is not None
    assert "Accounting system unavailable" in invoice.history.order_by("-id").first().reason

    assert read_invoice(invoice) == Status.READY
    assert Extraction.objects.filter(invoice=invoice).count() == 1


def test_unsupported_files_are_refused():
    with pytest.raises(UnsupportedFile, match="notes.txt"):
        create_batch([("notes.txt", b"hi"), sample("invoice_01.pdf")])
    assert not Invoice.objects.exists()


# --- Worker ---


def test_run_worker_once_reads_every_uploaded_invoice():
    create_batch([sample("invoice_01.pdf"), sample("invoice_09.pdf"), sample("invoice_10.jpg")])
    call_command("run_worker", "--once")
    assert statuses() == {
        "invoice_01.pdf": Status.READY,
        "invoice_09.pdf": Status.NEEDS_REVIEW,
        "invoice_10.jpg": Status.CANNOT_REGISTER,
    }


def test_worker_requeues_invoices_left_reading():
    invoice = create_batch([sample("invoice_01.pdf")]).invoices.get()
    Invoice.objects.filter(pk=invoice.pk).update(status=Status.READING)
    call_command("run_worker", "--once")
    invoice.refresh_from_db()
    assert invoice.status == Status.READY


def test_worker_survives_an_unexpected_error(monkeypatch):
    create_batch([sample("invoice_01.pdf"), sample("invoice_11.jpg")])
    from integrations.llm.replay import ReplayProvider

    original = ReplayProvider.transcribe

    def explode_on_first(self, document):
        if document.filename == "invoice_01.pdf":
            raise RuntimeError("boom")
        return original(self, document)

    monkeypatch.setattr(ReplayProvider, "transcribe", explode_on_first)
    call_command("run_worker", "--once")
    assert statuses() == {"invoice_01.pdf": Status.READ_FAILED, "invoice_11.jpg": Status.READY}
    assert Invoice.objects.get(original_filename="invoice_01.pdf").read_error == (
        "Unexpected error: boom"
    )
