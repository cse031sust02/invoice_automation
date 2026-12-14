# AGENTS.md

## Project

Invoice Automation: reads supplier invoices (PDFs, office scans, photos) with AI, checks what was read, and registers the correct invoices in the company's accounting system after a human confirms them.

## Tech Stack

- Python 3.13
- Django
- Django REST Framework (JSON endpoints only, for example progress polling)
- Django templates + a little vanilla JS for the UI
- SQLite
- Background worker: a Django management command (`run_worker`)
- LLM: behind a provider interface. Gemini or a local Ollama model, chosen in `.env`
- uv
- pytest
- Ruff
- Docker Compose

## API Versioning

All JSON routes are versioned under `/api/v1/`.
Register app URLs in `config/api_v1.py`.
UI pages are not versioned (`/`, `/upload/`, `/invoices/<id>/`, …).

## Architecture

Business logic must live in services.

Views:
- Handle HTTP request/response only.

Forms / Serializers:
- Validate input and shape output.

Services:
- Business logic and state changes: intake, reading, checking, registration.

Selectors:
- Database read/query logic.

Rules:
- Pure functions for normalization and checks. No database, no network. Fully unit-tested.

Models:
- Database structure and model-level constraints.

Integrations:
- External systems: the accounting API client and the LLM providers.
- Never called from views. Always through a service.

## AI Rules

1. The LLM **only transcribes**. It returns what is printed as raw text (for example `令和8年2月5日`, `△30,000`, `8%`) and lists handwritten marks separately.
2. The LLM does **not** convert dates, compute amounts, choose tax codes or partners, or decide if an invoice is correct.
3. All conversion and checking is deterministic Python in `rules/`, with tests.
4. A model's self-reported confidence is never used. "Needs review" comes only from failed checks.
5. Nothing is registered in the accounting system without a human's confirmation.

## Accounting API

- `mock_api/accounting_api.py` is a local copy of the accounting system's API, used for development and demos. **Never edit it.** Treat it as an external system we do not own.
- All calls go through `src/integrations/accounting/`.
- It keeps data in memory and has no idempotency key. After a timeout, check `GET /invoices` before retrying a `POST`.

## Commands

Start everything (web, worker, accounting API):
  docker compose up

Install:
  uv sync

Run development server:
  uv run python src/manage.py runserver

Run the worker:
  uv run python src/manage.py run_worker

Tests:
  uv run pytest

Run one test:
  uv run pytest src/apps/invoices/tests/test_rules.py

Lint:
  uv run ruff check .

Format:
  uv run ruff format .

Django checks:
  uv run python src/manage.py check

## Development Rules

1. Read the relevant spec in `specs/active/` before implementation. No spec, no code.
2. Do not start the next spec until the current one is approved.
3. Inspect existing patterns before creating new architecture.
4. Do not put business logic inside views.
5. Add tests for new behavior. Each acceptance criterion gets a test.
6. Tests never call a real LLM. Use the `replay` provider, which returns saved responses instead of calling a model, so tests are deterministic and need no API key.
7. Do not modify unrelated files. Never edit `mock_api/accounting_api.py`.
8. Do not introduce dependencies without justification.
9. Never commit `.env` or API keys. Send invoice data only to the configured LLM provider.
10. Never manually edit existing migrations.
11. Update documentation when architecture or behavior changes.

## Definition of Done

A task is complete only when:
- Acceptance criteria are satisfied.
- Tests are added.
- Existing tests pass.
- Ruff passes.
- Django system checks pass.
- `docker compose up` starts cleanly.
- Documentation is updated where necessary.
