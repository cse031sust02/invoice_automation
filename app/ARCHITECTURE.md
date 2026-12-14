# Architecture

## Overview

Invoice Automation turns supplier invoices into accounting entries without anyone retyping them. It rests on one rule:

> **The AI reads, the code checks, a human decides.**

## Services

`docker compose up` starts three containers.

| Service | What it runs | Port |
|---|---|---|
| `web` | Django: UI pages and JSON endpoints | 8000 |
| `worker` | `manage.py run_worker`: reads and checks uploaded invoices in the background | — |
| `accounting-api` | Local copy of the accounting system's API | 8080 |

`web` and `worker` share the SQLite database and the uploads folder through Docker volumes.

## Flow

```
Human ─── upload files ──> web ── save, status UPLOADED
                                        │
                                        ▼
                                     worker
                                 1. LLM transcribes the file (PDF or image) → raw fields
                                 2. Rules normalize (dates, ¥, units, tax codes)
                                 3. Rules check ──── GET /partners, GET /invoices ──> accounting-api
                                 4. Status: READY / NEEDS_REVIEW / CANNOT_REGISTER
                                        │
Human <─── progress, then confirm dialog
Human ─── "Register N" ──> web ── POST /invoices ──────────────────────> accounting-api
                                 └─ store ACC id or error in the invoice's history
Human ─── fix screen ──> correct → checks rerun → approve → POST /invoices
```

## Layers

```
HTTP Request
    │
    ▼
  View               HTTP in/out only
    │
    ▼
Form / Serializer    validate input, shape output
    │
    ▼
Service              business logic, state changes
  /     |      \
 ▼      ▼       ▼
Selector Rules   Integration
(DB)     (pure)  (accounting API, LLM)
 │
 ▼
Model
```

| Layer | Responsibility |
|---|---|
| Views | HTTP request/response only |
| Forms / Serializers | Input validation, output shape |
| Services | Business logic and state changes |
| Selectors | Database reads |
| Rules | Normalization and checks as pure functions |
| Models | Database structure and constraints |
| Integrations | Accounting API client, LLM providers |

## Checks

An invoice is **Ready** only when every check passes.

| # | Check | If it fails |
|---|---|---|
| 1 | Required fields present: supplier, invoice number, dates, at least one line, totals | Needs review |
| 2 | Dates are valid and due date ≥ issue date | Needs review |
| 3 | Σ line amounts = printed subtotal | Needs review |
| 4 | Tax per tax code = floor(subtotal for that code × rate) = printed tax | Needs review |
| 5 | Subtotal + tax = printed total | Needs review |
| 6 | No handwriting next to a field we send | Needs review |
| 7 | Supplier found in the partner master: registration number (登録番号) first, then name or alias | Can't register |
| 8 | Not already registered, and not uploaded twice in the same batch | Can't register |

**Why checks 3–5 are ours:** the accounting API recalculates totals from the lines we send, not from the paper. It cannot see a printed total that is wrong. Comparing printed and calculated values is the app's job.

## Statuses

```
UPLOADED → READING → READY ─────(confirm)──→ REGISTERING → REGISTERED
                   ├→ NEEDS_REVIEW ─(fix)─→ READY
                   ├→ CANNOT_REGISTER
                   └→ READ_FAILED            any of these ─(reject)→ REJECTED
```

| Status | Meaning |
|---|---|
| READY | All checks passed. Waiting for a human to confirm. |
| NEEDS_REVIEW | A human must decide something. |
| CANNOT_REGISTER | The accounting system would refuse it, or must not get it. |
| READ_FAILED | The file could not be read. |
| REGISTERING | Being sent, or sent without an answer. Looked up before any new send. |
| REGISTERED | Accepted by the accounting system. Has an `ACC-…` id. |
| REJECTED | A human decided not to register it. |

Every change of status is recorded with time, who (system or human) and why. Together with every correction (`Correction`), every answer a person gave instead of a check (`Decision`) and every send and lookup (`RegistrationAttempt`), it forms each invoice's timeline ("What happened") and the **Activity log** across all invoices. The **Invoices** page shows where each invoice is now; the Activity log shows everything that happened and who did it. The AI's original answer stays untouched in `Extraction`, so a corrected value can always be shown next to what the AI read.

**Never sent twice.** An invoice is claimed with one conditional update (READY → REGISTERING), so a double click or a second process sends nothing. After a timeout the app looks for the invoice in the accounting system before sending again, and the worker resolves stuck registrations at start-up by lookup only.

## AI Usage Limits

A rate limit or quota error from the LLM (HTTP 429) is temporary, not a bad file. The invoice goes back to UPLOADED and the worker pauses: Google's retry delay if given, else 60 s doubling up to 15 min. The reading page shows the pause. A successful reading clears it. Invoices that did fail to read can be put back in the queue with **Read again**.

## Accounting API Constraints

| Constraint | How we handle it |
|---|---|
| Dates must be `YYYY-MM-DD` | Normalize western, slash and 令和 dates |
| Amounts are integer JPY | Parse `¥`, commas, `△` (negative) |
| Tax as a code (`T10`, `T08`), not a rate | Map 10% → T10, 8% → T08 |
| Every line needs a non-empty `unit` | Default to 式 when none is printed |
| Only partners in `GET /partners` | Match before sending; otherwise Can't register |
| Duplicate = same partner + invoice number | Check our own records and `GET /invoices` before sending |
| Data kept in memory only | Our database is the record of what we registered |
| No idempotency key | After a timeout, check `GET /invoices` before retrying |

## Source Layout

```
src/
├── config/                       # settings, urls, api_v1
├── apps/invoices/
│   ├── models.py                 # Batch, Invoice, Extraction, CheckResult, StatusChange, RegistrationAttempt, Correction, Decision
│   ├── selectors.py, timeline.py     # queries; the story of each invoice
│   ├── services/                 # intake, reading, checking, registration, review, blocked
│   ├── rules/                    # normalize, checks, partners, payload, usage, reconcile
│   ├── views.py, forms.py, serializers.py, urls.py
│   ├── templates/invoices/
│   ├── management/commands/      # run_worker, process_folder, register_ready, transcribe,
│   │                             # usage_report, reconcile
│   └── tests/
└── integrations/
    ├── accounting/               # API client: typed calls, error mapping
    └── llm/                      # base (interface), gemini, ollama, replay, prompt
```

## Further Reading

- [Feature: invoice intake](docs/features/invoice-intake.md)
- [Decisions](docs/decisions/)
- [Running it for real: cost, time, limits](docs/production.md)
- [Sample invoices](docs/discovery/invoices.md)
- [UI prototype](docs/prototype/index.html)
