"""SPEC-008 additions: AI usage limits pause reading instead of failing invoices."""

from datetime import timedelta
from types import SimpleNamespace

import pytest
from django.core.management import call_command
from django.urls import reverse
from django.utils import timezone
from google.genai import errors

from apps.invoices.models import Invoice, ReaderPause, Status
from apps.invoices.services.intake import create_batch
from apps.invoices.services.pause import active_pause, pause_reader
from apps.invoices.services.reading import read_invoice
from integrations.llm import RateLimited
from integrations.llm.gemini import GeminiProvider, retry_delay_seconds
from integrations.llm.replay import ReplayProvider

from .conftest import SAMPLES_DIR

pytestmark = pytest.mark.django_db


def quota_error(delay: str | None = "37s") -> errors.APIError:
    details = [{"@type": "type.googleapis.com/google.rpc.RetryInfo", "retryDelay": delay}]
    body = {"error": {"code": 429, "message": "quota", "status": "RESOURCE_EXHAUSTED"}}
    if delay:
        body["error"]["details"] = details
    return errors.APIError(429, body)


class LimitedProvider:
    """Answers with a usage limit `limits` times, then like the replay provider."""

    name = "limited"

    def __init__(self, limits: int, retry_after: int | None = None):
        self.limits, self.retry_after, self.calls = limits, retry_after, 0

    def transcribe(self, document):
        self.calls += 1
        if self.calls <= self.limits:
            raise RateLimited("Gemini usage limit reached: quota", self.retry_after)
        return ReplayProvider().transcribe(document)


def upload(*names):
    batch = create_batch([(n, (SAMPLES_DIR / n).read_bytes()) for n in names])
    return batch, list(batch.invoices.order_by("id"))


# --- Gemini ---


def test_gemini_429_raises_rate_limited_without_retrying():
    calls = []

    class Models:
        def generate_content(self, **kwargs):
            calls.append(kwargs)
            raise quota_error("37s")

    provider = GeminiProvider("k", "m", client=SimpleNamespace(models=Models()), sleep=calls.append)
    from integrations.llm import Document

    with pytest.raises(RateLimited) as info:
        provider.transcribe(Document("a.pdf", "application/pdf", b"%PDF"))
    assert info.value.retry_after == 37
    assert len(calls) == 1  # one request, no sleeps


def test_retry_delay_parsing():
    assert retry_delay_seconds(quota_error("12.4s").details) == 12
    assert retry_delay_seconds(quota_error(None).details) is None
    assert retry_delay_seconds(None) is None


# --- Pause ---


def test_rate_limit_requeues_and_pauses(screens):
    batch, (invoice,) = upload("invoice_01.pdf")
    assert (
        read_invoice(invoice, provider=LimitedProvider(limits=1, retry_after=30)) == Status.UPLOADED
    )
    invoice.refresh_from_db()
    assert invoice.status == Status.UPLOADED
    assert invoice.data is None and invoice.read_error == ""
    assert "AI usage limit reached" in invoice.history.order_by("-id").first().reason
    pause = active_pause()
    assert pause and 25 <= (pause.paused_until - timezone.now()).total_seconds() <= 31


def test_worker_reads_nothing_while_paused_then_resumes(screens, monkeypatch):
    batch, invoices = upload("invoice_01.pdf", "invoice_11.jpg")
    pause_reader(retry_after=60)

    call_command("run_worker", "--once")
    assert set(Invoice.objects.values_list("status", flat=True)) == {Status.UPLOADED}

    ReaderPause.objects.update(paused_until=timezone.now() - timedelta(seconds=1))
    call_command("run_worker", "--once")
    assert set(Invoice.objects.values_list("status", flat=True)) == {Status.READY}
    assert ReaderPause.objects.get().consecutive == 0  # a good reading clears it


def test_consecutive_limits_double_up_to_15_minutes(screens):
    waits = []
    for _ in range(6):
        pause = pause_reader(retry_after=None)
        waits.append(round((pause.paused_until - timezone.now()).total_seconds() / 60, 1))
    assert waits == [1.0, 2.0, 4.0, 8.0, 15.0, 15.0]


def test_provider_delay_is_waited_in_full(screens):
    pause = pause_reader(retry_after=3 * 3600 + 29 * 60)  # Gemini's daily quota answer
    hours = (pause.paused_until - timezone.now()).total_seconds() / 3600
    assert 3.4 < hours < 3.5


def test_progress_reports_pause(clerk):
    batch, invoices = upload("invoice_01.pdf", "invoice_11.jpg")
    Invoice.objects.update(created_at=timezone.now() - timedelta(minutes=5))
    pause_reader(retry_after=120)
    data = clerk.get(reverse("api-batch-progress", args=[batch.pk])).json()
    assert data["paused_until"] is not None
    assert data["pause_reason"].startswith("AI usage limit reached")
    assert data["waiting_to_start"] is False


# --- Read again ---


def test_read_again_requeues_a_failed_invoice(clerk):
    batch, (invoice,) = upload("invoice_01.pdf")
    Invoice.objects.filter(pk=invoice.pk).update(status=Status.READ_FAILED, read_error="boom")
    page = clerk.get(reverse("invoice-detail", args=[invoice.pk])).content.decode()
    assert "Read again" in page

    response = clerk.post(reverse("invoice-read-again", args=[invoice.pk]))
    assert response.url == reverse("batch-progress", args=[batch.pk])
    invoice.refresh_from_db()
    assert (invoice.status, invoice.read_error) == (Status.UPLOADED, "")
    assert invoice.history.order_by("-id").first().actor == "clerk"

    call_command("run_worker", "--once")
    invoice.refresh_from_db()
    assert invoice.status == Status.READY


def test_read_again_refused_for_other_statuses(clerk):
    batch, (invoice,) = upload("invoice_01.pdf")
    response = clerk.post(reverse("invoice-read-again", args=[invoice.pk]))
    assert response.status_code == 302
    invoice.refresh_from_db()
    assert invoice.status == Status.UPLOADED
    assert not invoice.history.exists()
