# SPEC-007 — Registration Service and Registration Log

## Status
Completed

## Goal
Send the invoices a human confirmed to the accounting system exactly once each, and record what happened to every one of them.

## User Story
As an accounting clerk,
I want to register the Ready invoices I selected with one confirmation
so that they reach the accounting system without retyping, never twice, and I can see what was sent and what was not.

## Requirements

### Rules
- Only a human registers. `register_invoices(invoices, actor)` refuses `actor="system"`.
- Only **Ready** invoices are sent. Anything else is skipped with a reason.
- **Checks run again just before sending.** The partner list and the accounting system's invoices may have changed since reading. If the invoice is no longer Ready, it is not sent, and its new status and reason are logged.
- **Never send twice.** The API has no idempotency key, so:
  - A new status, **REGISTERING**, is claimed with one conditional update (`READY → REGISTERING` only if still `READY`). A second click or a second process finds nothing to claim.
  - `POST /invoices` is never retried blindly. When the outcome is unknown, we look first.

### Payload
`build_payload(data, partner_code) -> InvoicePayload` in `rules/payload.py` (pure):
- Lines as normalized: description, quantity, unit (`式` default), unit price, amount, tax code.
- `subtotal` = Σ line amounts, `tax_amount` = Σ floor per tax code, `total_amount` = subtotal + tax. These equal the printed values, because checks 3–5 passed.

### Outcomes

| API answer | Invoice becomes | Reason logged |
|---|---|---|
| 201 | **REGISTERED**, `accounting_id` stored | "Registered as ACC-0007" |
| `DUPLICATE_INVOICE` | CANNOT_REGISTER | "Already in the accounting system" |
| `PARTNER_NOT_FOUND` | CANNOT_REGISTER | API message |
| `AMOUNT_MISMATCH`, `UNKNOWN_TAX_CODE`, `DUE_DATE_BEFORE_ISSUE_DATE`, `VALIDATION_ERROR`, unknown code | NEEDS_REVIEW | API message. Logged as an error: our checks should have caught it |
| `UNAUTHORIZED` | READY (unchanged) | "Accounting API key rejected". The rest of the batch is not sent |
| Unavailable (refused, 5xx) | READY (unchanged) | "Accounting system unavailable". The rest of the batch is not sent |
| Timeout / connection lost | See below | |

**Unknown outcome (timeout).** Look up `GET /invoices` for the same partner and invoice number:
- Found, with the same total → REGISTERED (recovered), with that `accounting_id`.
- Found, different total → NEEDS_REVIEW: "A different invoice with this number is in the accounting system."
- Not found → send once more, then handle that answer as above.
- Lookup also fails → stays REGISTERING with "Outcome unknown". The next attempt (or the worker at start-up) does the lookup first; it never sends without looking.

### Model
`RegistrationAttempt`: `invoice`, `actor`, `payload` (JSON), `result` (`registered`, `recovered`, `rejected`, `unavailable`, `unknown`), `accounting_id`, `error_code`, `error_message`, `started_at`, `finished_at`. One row per `POST` (or lookup). Shown in the log screen (SPEC-010).

### Statuses
`ARCHITECTURE.md` and `set_status()` gain REGISTERING:

| From | To |
|---|---|
| READY | REGISTERING |
| REGISTERING | REGISTERED, READY, NEEDS_REVIEW, CANNOT_REGISTER |

REGISTERED is reachable only from REGISTERING (the direct `READY/NEEDS_REVIEW/CANNOT_REGISTER → REGISTERED` transitions are removed).

### Commands
- `manage.py register_ready [--batch N] [--yes]`: lists the Ready invoices with supplier, number and total, asks "Register N invoices · ¥total? [y/N]", then registers them as actor `cli:<username>` and prints one line each. `--yes` is for scripted demos.
- `run_worker` at start-up resolves invoices left in REGISTERING (lookup, as above).

### Registration log
`selectors.registration_log()` returns every invoice that left the queue (registered, waiting for review, not sent) with its latest reason and attempts, newest first. Used by SPEC-010.

## API
Calls the accounting API: `GET /partners`, `GET /invoices`, `POST /invoices`.

## Acceptance Criteria
- [x] `build_payload()` gives the API's own subtotal, tax and total for invoices 03 (8% and 10%) and 12 (discount line).
- [x] With the accounting API in-process: `process_folder` then `register_ready --yes` on the 12 samples registers **8 invoices, ¥3,519,715**, each with an `ACC-` id; 08 and 09 stay Needs review; 07 and 10 stay Can't register; `GET /invoices` lists exactly 8.
- [x] Running `register_ready --yes` again sends nothing.
- [x] `register_invoices(..., actor="system")` raises.
- [x] A non-Ready invoice is skipped; an invoice that is no longer Ready after the recheck is not sent.
- [x] Two registrations of the same invoice at once send one `POST`.
- [x] Each row of the outcomes table has a test (fake accounting client).
- [x] Timeout, then found with the same total → REGISTERED with that id and no second `POST`.
- [x] Timeout, then not found → one more `POST`.
- [x] Timeout, then lookup fails → stays REGISTERING; the next attempt looks up before sending.
- [x] `UNAUTHORIZED` or unavailable stops the batch; the rest stay Ready.
- [x] Every attempt is stored as a `RegistrationAttempt`; every status change has a reason.

## Security
- The API key is never stored in attempts or logs; payloads hold invoice data only.
- Registration needs a named actor; the UI (SPEC-008) will pass the logged-in user.

## Out of Scope
- Screens and the confirm dialog (SPEC-008).
- Approving a Needs review invoice after a fix (SPEC-009).
- Undoing a registration: the API has no delete for a single invoice. Wrong registrations are fixed in the accounting system and noted in the log.
