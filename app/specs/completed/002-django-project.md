# SPEC-002 — Django Project, Settings and `docker compose up`

## Status
Completed

## Goal
One command starts the web app, the worker and the accounting API, with settings read from the environment and a test setup every later spec builds on.

## User Story
As the developer,
I want `docker compose up` to start a working Django project next to the accounting API
so that every later feature has a place to live, a way to run and a way to be tested.

## Requirements

### Project
- `pyproject.toml` managed by uv, Python 3.13, with a committed `uv.lock`.
- `src/manage.py`, `src/config/` (`settings.py`, `urls.py`, `api_v1.py`, `wsgi.py`).
- `src/apps/invoices/`: empty app skeleton (`apps.py`, `models.py`, `urls.py`, `views.py`, `services/`, `rules/`, `tests/`), following the layout in `ARCHITECTURE.md`.
- `src/integrations/`: empty package for SPEC-003 and SPEC-004.

### Dependencies

| Package | Why |
|---|---|
| `django` (5.2 LTS) | Web framework, ORM, templates, management commands |
| `djangorestframework` | JSON endpoints under `/api/v1/` (progress polling) |
| `pytest`, `pytest-django` (dev) | Test runner |
| `ruff` (dev) | Lint and format |

No settings library: settings read `os.environ` directly. Compose loads `.env`; locally `uv run --env-file .env`.

### Settings (from environment)

| Variable | Default | Purpose |
|---|---|---|
| `DJANGO_SECRET_KEY` | dev-only value, refused when `DJANGO_DEBUG=0` | Signing |
| `DJANGO_DEBUG` | `1` | Debug mode |
| `DJANGO_ALLOWED_HOSTS` | `localhost,127.0.0.1` | Allowed hosts |
| `DATA_DIR` | `./data` | Holds `db.sqlite3` and `media/` (uploads) |
| `ACCOUNTING_API_URL` | `http://localhost:8080` | Used from SPEC-003 |
| `ACCOUNTING_API_KEY` | none | Used from SPEC-003 |
| `LLM_PROVIDER`, `LLM_MODEL`, `GEMINI_API_KEY` | `replay`, empty, empty | Used from SPEC-004 |

- SQLite with WAL mode, `transaction_mode=IMMEDIATE` and a 20 s timeout, so `web` and `worker` can write without "database is locked" errors.
- Language `ja`-friendly: `TIME_ZONE = "Asia/Tokyo"`, `USE_TZ = True`.

### Routes
- `GET /`: placeholder home page (Django template), replaced by the invoices list in SPEC-008.
- `GET /api/v1/health/`: `{"status": "ok", "database": "ok"}`.

### Worker
- `manage.py run_worker`: loop that wakes every few seconds and logs a heartbeat. The real job (reading invoices) comes in SPEC-004 onward.
- `--once` flag: run one pass and exit (for tests).

### Docker
- `Dockerfile` at `app/` root: `python:3.13-slim` + uv, installs from `uv.lock` (no dev dependencies).
- `compose.yaml` gains two services that share one image and one `data` volume:

| Service | Command | Depends on |
|---|---|---|
| `web` | `migrate`, then `runserver 0.0.0.0:8000` | `accounting-api` healthy |
| `worker` | `run_worker` | `web` started (migrations done) |

- Both use `env_file: .env` (optional) and `ACCOUNTING_API_URL=http://accounting-api:8080`.
- `runserver` is acceptable for a local demo; a production server (gunicorn) is listed under limits in SPEC-012.

## API
`GET /api/v1/health/`

## Acceptance Criteria
Each has a pytest test, except the last two, which are run by hand and recorded in the review.
- [x] `GET /api/v1/health/` returns 200 `{"status": "ok", "database": "ok"}`.
- [x] `GET /` returns 200 and renders the home template.
- [x] Settings read `ACCOUNTING_API_URL` and `DATA_DIR` from the environment.
- [x] With `DJANGO_DEBUG=0` and no `DJANGO_SECRET_KEY`, settings refuse to load.
- [x] SQLite connections run in WAL mode.
- [x] `run_worker --once` exits 0.
- [x] `uv run pytest`, `uv run ruff check .` and `uv run python src/manage.py check` pass.
- [x] `docker compose up` brings `accounting-api`, `web` and `worker` up; `curl localhost:8000/api/v1/health/` returns ok and `mock_api/smoke_test.sh` still passes.

## Security
- No secrets in the repository. `.env.example` lists every variable with safe values only.
- The default secret key works only in debug mode.

## Out of Scope
- Models, the accounting API client (SPEC-003), LLM providers (SPEC-004).
- Real UI screens (SPEC-008 onward).
- Production web server, static file serving, authentication.
