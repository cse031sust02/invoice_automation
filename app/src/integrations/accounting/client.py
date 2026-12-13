"""HTTP client for the accounting API. Standard library only."""

import json
import logging
import time
import urllib.error
import urllib.request
from typing import Any

from django.conf import settings

from integrations.accounting.errors import (
    AccountingRejected,
    AccountingTimeout,
    AccountingUnavailable,
    ErrorCode,
)
from integrations.accounting.types import (
    InvoicePayload,
    Partner,
    RegisteredInvoice,
    TaxCode,
)

log = logging.getLogger("integrations.accounting")


class AccountingClient:
    def __init__(
        self,
        base_url: str,
        api_key: str,
        timeout: float = 10.0,
        get_retries: int = 2,
        retry_backoff: float = 0.3,
    ):
        self.base_url = base_url.rstrip("/")
        self.api_key = api_key
        self.timeout = timeout
        self.get_retries = get_retries
        self.retry_backoff = retry_backoff

    # --- Public API ---

    def health(self) -> bool:
        """True if the API answers /health. Never raises."""
        try:
            data = self._request("GET", "/health", auth=False, retries=0)
        except Exception:
            return False
        return isinstance(data, dict) and data.get("status") == "ok"

    def list_partners(self) -> list[Partner]:
        data = self._request("GET", "/partners")
        return [Partner.from_api(p) for p in data["partners"]]

    def list_tax_codes(self) -> list[TaxCode]:
        data = self._request("GET", "/tax-codes")
        return [TaxCode.from_api(t) for t in data["tax_codes"]]

    def list_invoices(self) -> list[RegisteredInvoice]:
        data = self._request("GET", "/invoices")
        return [RegisteredInvoice.from_api(i) for i in data["invoices"]]

    def create_invoice(self, payload: InvoicePayload) -> RegisteredInvoice:
        """Register one invoice. Never retried: the API has no idempotency key."""
        data = self._request("POST", "/invoices", body=payload.to_json(), retries=0)
        return RegisteredInvoice.from_api(data)

    def delete_all_invoices(self) -> int:
        """Remove every registered invoice. Demo reset only."""
        data = self._request("DELETE", "/invoices", retries=0)
        return data["removed"]

    # --- HTTP ---

    def _request(
        self,
        method: str,
        path: str,
        body: dict[str, Any] | None = None,
        auth: bool = True,
        retries: int | None = None,
    ) -> Any:
        if retries is None:
            retries = self.get_retries if method == "GET" else 0
        attempt = 0
        while True:
            try:
                return self._send_once(method, path, body, auth)
            except (AccountingTimeout, AccountingUnavailable) as exc:
                if attempt >= retries:
                    raise
                attempt += 1
                log.warning("%s %s failed (%s), retry %d/%d", method, path, exc, attempt, retries)
                time.sleep(self.retry_backoff * attempt)

    def _send_once(self, method: str, path: str, body: dict[str, Any] | None, auth: bool) -> Any:
        headers = {"Accept": "application/json"}
        if auth:
            headers["X-API-Key"] = self.api_key
        data = None
        if body is not None:
            data = json.dumps(body, ensure_ascii=False).encode("utf-8")
            headers["Content-Type"] = "application/json"
        request = urllib.request.Request(
            self.base_url + path, data=data, headers=headers, method=method
        )

        started = time.monotonic()
        try:
            with urllib.request.urlopen(request, timeout=self.timeout) as response:
                status, raw = response.status, response.read()
        except urllib.error.HTTPError as exc:
            status, raw = exc.code, exc.read()
        except TimeoutError as exc:
            raise AccountingTimeout(f"{method} {path}: no answer in {self.timeout}s") from exc
        except urllib.error.URLError as exc:
            if isinstance(exc.reason, TimeoutError):
                raise AccountingTimeout(f"{method} {path}: no answer in {self.timeout}s") from exc
            raise _connection_error(method, path, exc.reason) from exc
        except OSError as exc:  # e.g. connection reset after the request was sent
            raise _connection_error(method, path, exc) from exc
        finally:
            elapsed_ms = (time.monotonic() - started) * 1000
        log.info("%s %s -> %s (%.0f ms)", method, path, status, elapsed_ms)

        return _unwrap(status, raw, method, path)


def _connection_error(method: str, path: str, reason: Any) -> Exception:
    """Connection refused means nothing was sent. Anything else during a write is unknown."""
    if isinstance(reason, ConnectionRefusedError) or method == "GET":
        return AccountingUnavailable(f"{method} {path}: {reason}")
    return AccountingTimeout(f"{method} {path}: connection lost ({reason}); outcome unknown")


def _unwrap(status: int, raw: bytes, method: str, path: str) -> Any:
    if status >= 500:
        raise AccountingUnavailable(f"{method} {path}: server error {status}")
    try:
        envelope = json.loads(raw)
    except (ValueError, UnicodeDecodeError) as exc:
        raise AccountingUnavailable(f"{method} {path}: response is not JSON") from exc
    if not isinstance(envelope, dict) or "success" not in envelope:
        raise AccountingUnavailable(f"{method} {path}: response is not the API envelope")

    if envelope["success"]:
        return envelope.get("data")

    error = envelope.get("error") or {}
    raw_code = error.get("code")
    raise AccountingRejected(
        code=ErrorCode.parse(raw_code),
        message=error.get("message", ""),
        details=error.get("details"),
        http_status=status,
        raw_code=raw_code,
    )


def get_client() -> AccountingClient:
    return AccountingClient(
        base_url=settings.ACCOUNTING_API_URL,
        api_key=settings.ACCOUNTING_API_KEY,
        timeout=settings.ACCOUNTING_API_TIMEOUT,
    )
