# Invoice Automation

Reads supplier invoices (PDFs, scans, photos) with AI, checks what was read, and registers the correct ones in the accounting system after a human confirms.

## How it works

1. **Upload** many invoices at once.
2. **AI reads** each one and returns the printed values.
3. **The system checks** totals, tax, supplier and duplicates.
4. **You confirm**: register the ready ones in one click, fix the rest.

## UI prototype

Open [docs/prototype/index.html](docs/prototype/index.html) in a browser. No server needed.

## Run

```bash
cp .env.example .env    # add your LLM API key
docker compose up
```

| URL | What |
|---|---|
| http://localhost:8000 | The app |
| http://localhost:8080/health | Accounting API |

Check the accounting API is up and behaving (safe to rerun, it resets its data):

```bash
./mock_api/smoke_test.sh
```

## Configuration

| Variable | Purpose |
|---|---|
| `DJANGO_DEBUG` | `1` for development. With `0`, `DJANGO_SECRET_KEY` is required |
| `DJANGO_SECRET_KEY` | Django signing key |
| `DJANGO_ALLOWED_HOSTS` | Comma-separated host names |
| `APP_USERNAME`, `APP_PASSWORD` | The login, created or updated at start-up |
| `LOGIN_PREFILL` | `1` (default): fill the login form with that account while `DJANGO_DEBUG=1`. Never when debug is off |
| `DATA_DIR` | Where the SQLite database and uploads live (`./data` locally, a volume in Docker) |
| `LLM_PROVIDER` | `gemini` or `replay` (saved answers, no key needed) |
| `LLM_MODEL` | Model name for the provider |
| `GEMINI_API_KEY` | API key |
| `ACCOUNTING_API_URL` | Accounting API address |
| `ACCOUNTING_API_KEY` | Accounting API key |
| `ACCOUNTING_API_TIMEOUT` | Seconds to wait for the accounting API (default 10) |

## Docs

| Doc | What it answers |
|---|---|
| [AGENTS.md](AGENTS.md) | Rules for writing code here |
| [WORKFLOW.md](WORKFLOW.md) | How the project is built |
| [ARCHITECTURE.md](ARCHITECTURE.md) | Flow, layers, checks, statuses |
| [docs/features/](docs/features/) | What each feature does |
| [docs/decisions/](docs/decisions/) | Why we chose X over Y |
| [specs/ROADMAP.md](specs/ROADMAP.md) | Build order |

## Development

```bash
uv sync
uv run --env-file .env python src/manage.py runserver
uv run pytest
uv run ruff check .
```
