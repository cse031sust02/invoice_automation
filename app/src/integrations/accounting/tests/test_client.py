"""SPEC-003: accounting API client, tested against the real API run in-process."""

import threading
import time
from datetime import date
from decimal import Decimal
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from conftest import MOCK_API_KEY, MOCK_API_PATH, free_port
from integrations.accounting import (
    AccountingClient,
    AccountingRejected,
    AccountingTimeout,
    AccountingUnavailable,
    ErrorCode,
    InvoiceLine,
    InvoicePayload,
    RegisteredInvoice,
)

CHECKSUM = "e2275d13ef576edbaa2e3fc83ee68188165a9a351470978116cc378b2092f177"


def make_payload(**overrides) -> InvoicePayload:
    fields = {
        "partner_code": "P-1001",
        "invoice_number": "YM-2026-0107",
        "issue_date": date(2026, 1, 7),
        "due_date": date(2026, 2, 28),
        "lines": (
            InvoiceLine("Precision part A-100", "pcs", 150000, "T10", 120, 1250),
            InvoiceLine("Packing and freight", "lot", 18000, "T10"),
        ),
        "subtotal": 168000,
        "tax_amount": 16800,
        "total_amount": 184800,
    }
    fields.update(overrides)
    return InvoicePayload(**fields)


@pytest.fixture
def client(accounting_api_url):
    return AccountingClient(accounting_api_url, MOCK_API_KEY, timeout=2, retry_backoff=0)


# --- Reads ---


def test_list_partners(client):
    partners = client.list_partners()
    assert len(partners) == 5
    yamada = next(p for p in partners if p.code == "P-1001")
    assert yamada.name == "株式会社山田製作所"
    assert "ヤマダ製作所" in yamada.aliases
    assert yamada.registration_no == "T1010001000101"


def test_list_tax_codes(client):
    rates = {t.code: t.rate for t in client.list_tax_codes()}
    assert rates == {"T10": Decimal("0.1"), "T08": Decimal("0.08")}


# --- Register ---


def test_create_invoice_then_list(client):
    registered = client.create_invoice(make_payload())
    assert isinstance(registered, RegisteredInvoice)
    assert registered.accounting_id.startswith("ACC-")
    assert registered.issue_date == date(2026, 1, 7)
    assert registered.line_count == 2
    assert client.list_invoices() == [registered]


def test_delete_all_invoices(client):
    client.create_invoice(make_payload())
    assert client.delete_all_invoices() == 1
    assert client.list_invoices() == []


# --- Rejections ---


def _rejected(call) -> AccountingRejected:
    with pytest.raises(AccountingRejected) as info:
        call()
    return info.value


def test_wrong_key_is_unauthorized(accounting_api_url):
    client = AccountingClient(accounting_api_url, "wrong-key", retry_backoff=0)
    error = _rejected(client.list_partners)
    assert (error.code, error.http_status) == (ErrorCode.UNAUTHORIZED, 401)


@pytest.mark.parametrize(
    ("overrides", "code", "status"),
    [
        ({"partner_code": "P-9999"}, ErrorCode.PARTNER_NOT_FOUND, 400),
        (
            {"lines": (InvoiceLine("x", "式", 168000, "T05"),)},
            ErrorCode.UNKNOWN_TAX_CODE,
            400,
        ),
        ({"due_date": date(2026, 1, 1)}, ErrorCode.DUE_DATE_BEFORE_ISSUE_DATE, 400),
        ({"total_amount": 184801}, ErrorCode.AMOUNT_MISMATCH, 422),
    ],
)
def test_business_rejections(client, overrides, code, status):
    error = _rejected(lambda: client.create_invoice(make_payload(**overrides)))
    assert (error.code, error.http_status) == (code, status)


def test_duplicate_invoice(client):
    client.create_invoice(make_payload())
    error = _rejected(lambda: client.create_invoice(make_payload()))
    assert (error.code, error.http_status) == (ErrorCode.DUPLICATE_INVOICE, 409)
    assert error.details == {"partner_code": "P-1001", "invoice_number": "YM-2026-0107"}


def test_bad_date_format_is_validation_error(client):
    body = make_payload().to_json() | {"issue_date": "2026/01/07"}
    error = _rejected(lambda: client._request("POST", "/invoices", body=body))
    assert (error.code, error.http_status) == (ErrorCode.VALIDATION_ERROR, 422)


# --- Fake server for failure modes ---


class FakeServer:
    """Answers every request with a fixed response, optionally after a delay."""

    def __init__(self, status=200, body=b"{}", delay=0.0):
        outer = self
        self.requests: list[tuple[str, str]] = []

        class Handler(BaseHTTPRequestHandler):
            def _answer(self):
                outer.requests.append((self.command, self.path))
                length = int(self.headers.get("Content-Length") or 0)
                self.rfile.read(length)
                time.sleep(delay)
                try:
                    self.send_response(status)
                    self.send_header("Content-Length", str(len(body)))
                    self.end_headers()
                    self.wfile.write(body)
                except OSError:
                    pass

            do_GET = do_POST = do_DELETE = _answer

            def log_message(self, *args):
                pass

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self.server.server_address[1]}"
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def close(self):
        self.server.shutdown()
        self.server.server_close()


@pytest.fixture
def fake_server():
    servers = []

    def start(**kwargs) -> FakeServer:
        server = FakeServer(**kwargs)
        servers.append(server)
        return server

    yield start
    for server in servers:
        server.close()


def test_unknown_error_code_maps_to_unknown(fake_server):
    body = b'{"success": false, "data": null, "error": {"code": "RATE_LIMITED", "message": "m"}}'
    server = fake_server(status=429, body=body)
    error = _rejected(AccountingClient(server.url, "k", retry_backoff=0).list_partners)
    assert error.code is ErrorCode.UNKNOWN
    assert error.raw_code == "RATE_LIMITED"


def test_post_timeout_is_sent_once(fake_server):
    server = fake_server(delay=1.0)
    client = AccountingClient(server.url, "k", timeout=0.2, retry_backoff=0)
    with pytest.raises(AccountingTimeout):
        client.create_invoice(make_payload())
    time.sleep(0.1)
    assert server.requests == [("POST", "/invoices")]


def test_get_connection_refused_is_retried_then_unavailable(monkeypatch):
    client = AccountingClient(
        f"http://127.0.0.1:{free_port()}", "k", get_retries=2, retry_backoff=0
    )
    calls = []
    original = client._send_once
    monkeypatch.setattr(client, "_send_once", lambda *a: calls.append(a) or original(*a))
    with pytest.raises(AccountingUnavailable):
        client.list_partners()
    assert len(calls) == 3


@pytest.mark.parametrize(
    ("status", "body"),
    [(500, b'{"success": false}'), (200, b"<html>not json</html>"), (200, b'{"ok": true}')],
)
def test_server_error_or_bad_body_is_unavailable(fake_server, status, body):
    server = fake_server(status=status, body=body)
    with pytest.raises(AccountingUnavailable):
        AccountingClient(server.url, "k", get_retries=0).list_partners()


def test_health(client):
    assert client.health() is True
    assert AccountingClient(f"http://127.0.0.1:{free_port()}", "k").health() is False


def test_accounting_api_source_is_unchanged():
    import hashlib

    assert hashlib.sha256(MOCK_API_PATH.read_bytes()).hexdigest() == CHECKSUM
