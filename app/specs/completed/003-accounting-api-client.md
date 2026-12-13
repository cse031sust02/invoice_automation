# SPEC-003 — Accounting API Client

## Status
Completed

## Goal
One typed client is the only way the app talks to the accounting system, and it turns every response into either typed data or a typed error.

## User Story
As the developer,
I want a client that returns partners, tax codes and invoices as Python objects and raises clear errors
so that services can decide what to do without parsing HTTP or JSON themselves.

## Requirements

### Location
`src/integrations/accounting/`
- `types.py`: dataclasses for requests and responses.
- `errors.py`: error classes and the error-code enum.
- `client.py`: `AccountingClient` and `get_client()` (built from settings).

### HTTP
- Standard library `urllib`. No new dependency: the API is small, JSON-only and local.
- Every request sends `X-API-Key` and has a timeout (`ACCOUNTING_API_TIMEOUT`, default 10 s).
- `GET` requests retry up to 2 times on connection errors or timeouts.
- `POST /invoices` is **never retried** by the client. The API has no idempotency key, so a retry after a timeout could register twice. The registration service (SPEC-007) checks `GET /invoices` first.

### Methods

| Method | Calls | Returns |
|---|---|---|
| `health()` | `GET /health` | `bool` (never raises) |
| `list_partners()` | `GET /partners` | `list[Partner]` |
| `list_tax_codes()` | `GET /tax-codes` | `list[TaxCode]` |
| `list_invoices()` | `GET /invoices` | `list[RegisteredInvoice]` |
| `create_invoice(payload)` | `POST /invoices` | `RegisteredInvoice` (with `accounting_id`) |
| `delete_all_invoices()` | `DELETE /invoices` | `int` removed. Demo reset only |

### Types

| Type | Fields |
|---|---|
| `Partner` | `code`, `name`, `aliases`, `registration_no` |
| `TaxCode` | `code`, `rate` (`Decimal`), `label` |
| `InvoiceLine` | `description`, `quantity`, `unit`, `unit_price`, `amount`, `tax_code` |
| `InvoicePayload` | `partner_code`, `invoice_number`, `issue_date` (`date`), `due_date` (`date`), `lines`, `subtotal`, `tax_amount`, `total_amount`; `to_json()` |
| `RegisteredInvoice` | `accounting_id`, `partner_code`, `invoice_number`, `issue_date`, `due_date`, `subtotal`, `tax_amount`, `total_amount`, `line_count` |

`InvoicePayload.to_json()` writes dates as `YYYY-MM-DD` and `currency: "JPY"`. Amounts are `int` in every type.

### Errors

| Error | When | Meaning for the caller |
|---|---|---|
| `AccountingRejected` | API answered `success: false` | Has `code` (enum), `message`, `details`, `http_status` |
| `AccountingTimeout` | No answer in time | For `POST`: outcome **unknown**. Check before retrying |
| `AccountingUnavailable` | Connection refused, 5xx, or a body that isn't the envelope | System down. Safe to try later |

All three share the base class `AccountingError`.

`ErrorCode` enum: `UNAUTHORIZED`, `PARTNER_NOT_FOUND`, `UNKNOWN_TAX_CODE`, `DUE_DATE_BEFORE_ISSUE_DATE`, `DUPLICATE_INVOICE`, `AMOUNT_MISMATCH`, `VALIDATION_ERROR`, `NOT_FOUND`, and `UNKNOWN` for any code we don't recognise.

What each code means for an invoice's status is decided by the registration service (SPEC-007), not the client.

### Health
- New service `apps/invoices/services/system.py`: `system_status()` returns database and accounting API state. Views call the service, never the client.
- `GET /api/v1/health/` adds `"accounting_api": "ok" | "down"`. `status` stays `ok` when only the accounting API is down, because the app can still read invoices.

### Settings
- `ACCOUNTING_API_TIMEOUT` (seconds, default `10`), added to `.env.example` and the README.

## API
`GET /api/v1/health/` → `{"status": "ok", "database": "ok", "accounting_api": "ok" | "down"}`

## Acceptance Criteria
Tests run the real accounting API (`mock_api/accounting_api.py`) in-process on a random port, so they test the true contract with no Docker and no network. Timeout and outage cases use a small fake server.
- [x] `list_partners()` returns 5 `Partner` objects with registration numbers and aliases.
- [x] `list_tax_codes()` returns `T10` at 0.10 and `T08` at 0.08.
- [x] `create_invoice()` with a valid payload returns a `RegisteredInvoice` with an `ACC-` id, and `list_invoices()` then contains it.
- [x] Each error case raises `AccountingRejected` with the right `ErrorCode` and HTTP status: wrong key (401), unknown partner (400), unknown tax code (400), due before issue (400), duplicate (409), amount mismatch (422), bad date format (422).
- [x] An unrecognised error code maps to `ErrorCode.UNKNOWN` instead of crashing.
- [x] A `POST` that times out raises `AccountingTimeout` and is sent exactly once.
- [x] A `GET` that fails to connect is retried, then raises `AccountingUnavailable`.
- [x] A 5xx or non-JSON response raises `AccountingUnavailable`.
- [x] `health()` returns `False` when the API is down, without raising.
- [x] `/api/v1/health/` reports `accounting_api: ok` when it is up and `down` when it is not, with status 200 either way.
- [x] In Docker, `curl localhost:8000/api/v1/health/` shows `accounting_api: ok` (by hand).
- [x] `mock_api/accounting_api.py` checksum is unchanged.

## Security
- The API key comes only from settings, is sent only to `ACCOUNTING_API_URL`, and is never logged.
- Logs record the method, path, status and time, never request bodies.

## Out of Scope
- Mapping error codes to invoice statuses, and the check-before-retry flow (SPEC-007).
- Partner matching (SPEC-006).
- Caching the partner master.
