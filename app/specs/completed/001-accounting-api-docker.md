# SPEC-001 — Accounting API Running Locally in Docker

## Status
Completed

## Goal
Run a local copy of the accounting system's API with one command, unchanged, so every later spec can be built and demoed against it.

## User Story
As the developer,
I want the accounting API to start inside Docker Compose next to the app
so that I can develop and demo registration without a separate manual step.

## Requirements
- `mock_api/accounting_api.py`: the accounting API source, copied byte for byte from the vendor's published code. Standard library only.
- `mock_api/accounting_api.py.sha256`: its checksum, so any edit is caught (`sha256sum -c`).
- `mock_api/Dockerfile`: `python:3.13-slim`, no extra packages, runs `python accounting_api.py`, exposes 8080.
- `compose.yaml` at `app/` root with one service, `accounting-api`:
  - port `8080:8080`
  - healthcheck on `GET /health` (Python one-liner, since the slim image has no curl)
  - `restart: unless-stopped`
- `mock_api/smoke_test.sh`: calls the running API with curl and exits non-zero on any failure.
- `.env.example` with `ACCOUNTING_API_URL` and `ACCOUNTING_API_KEY` (the demo key only; real `.env` stays out of git).
- `.gitignore` covering `.env`, `__pycache__/`, `.venv/`, `*.sqlite3`, `media/`.

| Why a container, not `python3 accounting_api.py` | |
|---|---|
| One command | `docker compose up` starts everything, as `AGENTS.md` promises |
| Same network | `web` and `worker` (SPEC-002) reach it as `http://accounting-api:8080` |
| Health-gated | Later services use `depends_on: condition: service_healthy` |

## API
None of our own. Exercises the accounting API:
- `GET /health`
- `GET /partners`, `GET /tax-codes`, `GET /invoices`
- `POST /invoices`, `DELETE /invoices`

## Acceptance Criteria
Checked by `mock_api/smoke_test.sh` against `docker compose up`.
- [x] `sha256sum -c mock_api/accounting_api.py.sha256` passes.
- [x] `docker compose up -d accounting-api` reports the service as `healthy`.
- [x] `GET /health` returns 200 with no API key.
- [x] `GET /partners` without a key returns 401 `UNAUTHORIZED`; with the key returns 5 partners.
- [x] `GET /tax-codes` returns `T10` and `T08`.
- [x] `POST /invoices` with the documented sample payload returns 201 and an `ACC-0001` id; the same POST again returns 409 `DUPLICATE_INVOICE`.
- [x] `DELETE /invoices` empties the list, so the smoke test can be run repeatedly.

## Security
- Only the demo key goes in `.env.example`. `.env` is git-ignored.
- Port 8080 is for local development only.

## Out of Scope
- Django, `web` and `worker` services, `pyproject.toml`, pytest (SPEC-002).
- The typed API client and error mapping (SPEC-003).
- Any change to the API's behaviour.
