"""SPEC-007: registration service, never sending twice, and the registration log."""

import io
from datetime import timedelta
from pathlib import Path

import pytest
from django.core.management import call_command
from django.utils import timezone

from apps.invoices import selectors
from apps.invoices.models import Invoice, RegistrationAttempt, Status
from apps.invoices.rules.normalize import invoice_from_data
from apps.invoices.rules.payload import build_payload
from apps.invoices.services.intake import create_batch
from apps.invoices.services.reading import read_invoice
from apps.invoices.services.registration import (
    NotAHuman,
    register_invoice,
    register_invoices,
    resolve_stuck_registrations,
)
from apps.invoices.services.status import claim_for_registration
from conftest import MOCK_API_KEY
from integrations.accounting import (
    AccountingClient,
    AccountingRejected,
    AccountingTimeout,
    AccountingUnavailable,
    ErrorCode,
    InvoicePayload,
)

pytestmark = pytest.mark.django_db

SAMPLES_DIR = Path(__file__).resolve().parents[4] / "samples" / "invoices"
ACTOR = "clerk"


@pytest.fixture(autouse=True)
def _setup(settings, tmp_path, accounting_api_url):
    settings.MEDIA_ROOT = tmp_path
    settings.LLM_PROVIDER = "replay"
    settings.ACCOUNTING_API_URL = accounting_api_url


class FakeClient(AccountingClient):
    """The real in-process API, with failures injected per call.

    `post_plan` / `list_plan` items: "ok", "lost" (sent, then no answer), "timeout" (never
    arrived), or an exception to raise. Empty plan → "ok".
    """

    def __init__(self, url, post_plan=(), list_plan=()):
        super().__init__(url, MOCK_API_KEY, retry_backoff=0)
        self.post_plan, self.list_plan = list(post_plan), list(list_plan)
        self.posts = 0

    def create_invoice(self, payload):
        self.posts += 1
        step = self.post_plan.pop(0) if self.post_plan else "ok"
        if step == "ok":
            return super().create_invoice(payload)
        if step == "lost":
            super().create_invoice(payload)
            raise AccountingTimeout("no answer")
        if step == "timeout":
            raise AccountingTimeout("no answer")
        raise step

    def list_invoices(self):
        step = self.list_plan.pop(0) if self.list_plan else "ok"
        if step != "ok":
            raise step
        return super().list_invoices()


@pytest.fixture
def client(accounting_api_url):
    return FakeClient(accounting_api_url)


def ready(*names) -> list[Invoice]:
    batch = create_batch([(n, (SAMPLES_DIR / n).read_bytes()) for n in names])
    invoices = list(batch.invoices.order_by("id"))
    for invoice in invoices:
        read_invoice(invoice)
        invoice.refresh_from_db()
    return invoices


def registered_in_api(url) -> list:
    return AccountingClient(url, MOCK_API_KEY).list_invoices()


# --- Payload ---


@pytest.mark.parametrize("name", ["invoice_03.pdf", "invoice_12.jpg"])
def test_payload_totals_equal_printed_values(name):
    (invoice,) = ready(name)
    data = invoice_from_data(invoice.data)
    payload = build_payload(data, invoice.partner_code)
    assert payload["subtotal"] == data.subtotal
    assert payload["total_amount"] == data.total
    assert payload["subtotal"] + payload["tax_amount"] == payload["total_amount"]
    assert all(line["unit"] for line in payload["lines"])


# --- End to end on the 12 samples ---


def test_samples_register_eight_for_the_expected_total(accounting_api_url):
    call_command("process_folder", str(SAMPLES_DIR), stdout=io.StringIO())
    out = io.StringIO()
    call_command("register_ready", "--yes", stdout=out)

    registered = Invoice.objects.filter(status=Status.REGISTERED)
    assert registered.count() == 8
    assert all(i.accounting_id.startswith("ACC-") for i in registered)
    assert sum(invoice_from_data(i.data).total for i in registered) == 3_519_715
    assert "Registered 8 invoices · ¥3,519,715" in out.getvalue()
    assert set(
        Invoice.objects.exclude(status=Status.REGISTERED).values_list("original_filename", "status")
    ) == {
        ("invoice_07.jpg", Status.CANNOT_REGISTER),
        ("invoice_08.jpg", Status.NEEDS_REVIEW),
        ("invoice_09.pdf", Status.NEEDS_REVIEW),
        ("invoice_10.jpg", Status.CANNOT_REGISTER),
    }
    in_api = registered_in_api(accounting_api_url)
    assert len(in_api) == 8
    assert {r.accounting_id for r in in_api} == set(
        registered.values_list("accounting_id", flat=True)
    )

    again = io.StringIO()
    call_command("register_ready", "--yes", stdout=again)
    assert "Nothing to register" in again.getvalue()
    assert len(registered_in_api(accounting_api_url)) == 8


def test_register_ready_needs_confirmation(monkeypatch):
    ready("invoice_01.pdf")
    monkeypatch.setattr("builtins.input", lambda _: "n")
    with pytest.raises(Exception, match="Nothing was sent"):
        call_command("register_ready", stdout=io.StringIO())
    assert not Invoice.objects.filter(status=Status.REGISTERED).exists()


# --- Who and what may be sent ---


def test_system_cannot_register(client):
    (invoice,) = ready("invoice_01.pdf")
    with pytest.raises(NotAHuman):
        register_invoices([invoice], actor="system", client=client)


def test_non_ready_invoice_is_skipped(client):
    (invoice,) = ready("invoice_09.pdf")
    (result,) = register_invoices([invoice], ACTOR, client)
    assert (result.sent, result.status) == (False, Status.NEEDS_REVIEW)
    assert client.posts == 0


def test_no_longer_ready_after_recheck_is_not_sent(client, accounting_api_url):
    (invoice,) = ready("invoice_01.pdf")
    # Someone registers the same invoice in the accounting system meanwhile.
    AccountingClient(accounting_api_url, MOCK_API_KEY).create_invoice(
        InvoicePayload.from_json(
            build_payload(invoice_from_data(invoice.data), invoice.partner_code)
        )
    )
    (result,) = register_invoices([invoice], ACTOR, client)
    assert (result.sent, result.status) == (False, Status.CANNOT_REGISTER)
    assert "already in the accounting system" in result.reason
    assert client.posts == 0


# --- Never twice ---


def test_claim_succeeds_only_once():
    (invoice,) = ready("invoice_01.pdf")
    other_copy = Invoice.objects.get(pk=invoice.pk)
    assert claim_for_registration(invoice, ACTOR) is True
    assert claim_for_registration(other_copy, ACTOR) is False


def test_second_click_while_sending_sends_nothing(client):
    (invoice,) = ready("invoice_01.pdf")
    claim_for_registration(invoice, ACTOR)  # first request is sending right now
    (result,) = register_invoices([invoice], ACTOR, client)
    assert (result.sent, result.reason) == (False, "Not sent: already being registered.")
    assert client.posts == 0


# --- Outcomes table ---


def rejected(code, status=400):
    return AccountingRejected(ErrorCode(code), f"{code} message", None, status, code)


@pytest.mark.parametrize(
    ("code", "expected"),
    [
        ("DUPLICATE_INVOICE", Status.CANNOT_REGISTER),
        ("PARTNER_NOT_FOUND", Status.CANNOT_REGISTER),
        ("AMOUNT_MISMATCH", Status.NEEDS_REVIEW),
        ("UNKNOWN_TAX_CODE", Status.NEEDS_REVIEW),
        ("DUE_DATE_BEFORE_ISSUE_DATE", Status.NEEDS_REVIEW),
        ("VALIDATION_ERROR", Status.NEEDS_REVIEW),
        ("UNKNOWN", Status.NEEDS_REVIEW),
    ],
)
def test_refusals(accounting_api_url, code, expected):
    (invoice,) = ready("invoice_01.pdf")
    client = FakeClient(accounting_api_url, post_plan=[rejected(code)])
    (result,) = register_invoices([invoice], ACTOR, client)
    assert (result.sent, result.status) == (True, expected)
    assert f"refused it ({code})" in result.reason
    attempt = invoice.attempts.get()
    assert (attempt.result, attempt.error_code) == (RegistrationAttempt.Result.REJECTED, code)


def test_success_stores_accounting_id_and_attempt(client):
    (invoice,) = ready("invoice_01.pdf")
    (result,) = register_invoices([invoice], ACTOR, client)
    invoice.refresh_from_db()
    assert (invoice.status, invoice.accounting_id) == (Status.REGISTERED, "ACC-0001")
    assert result.reason == "Registered as ACC-0001."
    attempt = invoice.attempts.get()
    assert (attempt.result, attempt.actor, attempt.payload["invoice_number"]) == (
        "registered",
        ACTOR,
        "YM-2026-0107",
    )
    assert "api_key" not in str(attempt.payload).lower()
    reasons = list(invoice.history.order_by("id").values_list("to_status", "actor", "reason"))
    assert reasons[-2:] == [
        (Status.REGISTERING, ACTOR, "Sending to the accounting system."),
        (Status.REGISTERED, ACTOR, "Registered as ACC-0001."),
    ]
    assert all(reason for _, _, reason in reasons)


@pytest.mark.parametrize(
    ("failure", "message"),
    [
        (rejected("UNAUTHORIZED", 401), "API key was rejected"),
        (AccountingUnavailable("down"), "unavailable"),
    ],
)
def test_system_wide_failure_stops_the_batch(accounting_api_url, failure, message):
    invoices = ready("invoice_01.pdf", "invoice_02.pdf", "invoice_03.pdf")
    client = FakeClient(accounting_api_url, post_plan=[failure])
    results = register_invoices(invoices, ACTOR, client)
    assert client.posts == 1
    assert [r.status for r in results] == [Status.READY] * 3
    assert all(message in r.reason and not r.accounting_id for r in results)


def test_outage_during_recheck_stops_the_batch(accounting_api_url, monkeypatch):
    invoices = ready("invoice_01.pdf", "invoice_02.pdf")
    client = FakeClient(accounting_api_url)

    def down():
        raise AccountingUnavailable("x")

    monkeypatch.setattr(client, "list_partners", down)
    results = register_invoices(invoices, ACTOR, client)
    assert client.posts == 0
    assert all("unavailable" in r.reason for r in results)


# --- Unknown outcome (timeouts) ---


def test_timeout_then_found_is_registered_without_second_post(accounting_api_url):
    (invoice,) = ready("invoice_01.pdf")
    client = FakeClient(accounting_api_url, post_plan=["lost"])
    (result,) = register_invoices([invoice], ACTOR, client)
    assert (result.status, result.accounting_id) == (Status.REGISTERED, "ACC-0001")
    assert "confirmed by lookup" in result.reason
    assert client.posts == 1
    assert len(registered_in_api(accounting_api_url)) == 1
    assert list(invoice.attempts.order_by("id").values_list("kind", "result")) == [
        ("send", "unknown"),
        ("lookup", "recovered"),
    ]


def test_timeout_then_not_found_sends_once_more(accounting_api_url):
    (invoice,) = ready("invoice_01.pdf")
    client = FakeClient(accounting_api_url, post_plan=["timeout", "ok"])
    (result,) = register_invoices([invoice], ACTOR, client)
    assert result.status == Status.REGISTERED
    assert client.posts == 2
    assert len(registered_in_api(accounting_api_url)) == 1


def test_two_timeouts_and_not_found_goes_back_to_ready(accounting_api_url):
    (invoice,) = ready("invoice_01.pdf")
    client = FakeClient(accounting_api_url, post_plan=["timeout", "timeout"])
    (result,) = register_invoices([invoice], ACTOR, client)
    assert result.status == Status.READY
    assert client.posts == 2
    assert "did not confirm it" in result.reason


def test_timeout_then_lookup_fails_stays_registering_and_looks_first_next_time(
    accounting_api_url,
):
    (invoice,) = ready("invoice_01.pdf")
    client = FakeClient(
        accounting_api_url, post_plan=["lost"], list_plan=["ok", AccountingUnavailable("x")]
    )
    # list_plan[0] is the recheck's GET /invoices; [1] is the lookup after the timeout.
    (result,) = register_invoices([invoice], ACTOR, client)
    assert result.status == Status.REGISTERING
    assert "outcome is unknown" in result.reason

    (result,) = register_invoices([invoice], ACTOR, client)
    assert (result.status, result.accounting_id) == (Status.REGISTERED, "ACC-0001")
    assert client.posts == 1


def test_duplicate_after_lost_answer_is_recovered(accounting_api_url):
    (invoice,) = ready("invoice_01.pdf")
    # First send arrives but the answer is lost; the lookup misses it (slow write);
    # the retry then gets DUPLICATE_INVOICE: that is our own first send.
    client = FakeClient(accounting_api_url, post_plan=["lost", "ok"])
    original_list = client.list_invoices
    calls = {"n": 0}

    def list_missing_first_lookup():
        calls["n"] += 1
        return [] if calls["n"] == 2 else original_list()

    client.list_invoices = list_missing_first_lookup
    (result,) = register_invoices([invoice], ACTOR, client)
    assert (result.status, result.accounting_id) == (Status.REGISTERED, "ACC-0001")
    assert len(registered_in_api(accounting_api_url)) == 1


# --- Worker start-up recovery ---


def stuck(invoice, accounting_api_url, arrived: bool):
    client = FakeClient(
        accounting_api_url,
        post_plan=["lost" if arrived else "timeout"],
        list_plan=["ok", AccountingUnavailable("x")],
    )
    register_invoices([invoice], ACTOR, client)
    invoice.refresh_from_db()
    assert invoice.status == Status.REGISTERING


def test_worker_resolves_stuck_registration_found(accounting_api_url):
    (invoice,) = ready("invoice_01.pdf")
    stuck(invoice, accounting_api_url, arrived=True)
    assert resolve_stuck_registrations(FakeClient(accounting_api_url)) == 1
    invoice.refresh_from_db()
    assert (invoice.status, invoice.accounting_id) == (Status.REGISTERED, "ACC-0001")


def test_worker_never_sends_when_resolving(accounting_api_url):
    (invoice,) = ready("invoice_01.pdf")
    stuck(invoice, accounting_api_url, arrived=False)
    client = FakeClient(accounting_api_url)
    resolve_stuck_registrations(client)
    invoice.refresh_from_db()
    assert invoice.status == Status.READY
    assert client.posts == 0


def test_worker_leaves_a_send_in_progress_alone(accounting_api_url):
    (invoice,) = ready("invoice_01.pdf")
    claim_for_registration(invoice, ACTOR)
    assert resolve_stuck_registrations(FakeClient(accounting_api_url)) == 0
    # ...unless it is stale: the sender died.
    Invoice.objects.filter(pk=invoice.pk).update(updated_at=timezone.now() - timedelta(minutes=5))
    assert resolve_stuck_registrations(FakeClient(accounting_api_url)) == 1


def test_single_invoice_api(client):
    (invoice,) = ready("invoice_11.jpg")
    assert register_invoice(invoice, ACTOR, client).status == Status.REGISTERED


# --- Log ---


def test_registration_log_lists_handled_invoices_newest_first(client):
    invoices = ready("invoice_01.pdf", "invoice_09.pdf")
    register_invoices([invoices[0]], ACTOR, client)
    log = list(selectors.registration_log())
    assert [i.original_filename for i in log] == ["invoice_01.pdf", "invoice_09.pdf"]
