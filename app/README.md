# Invoice Automation

Reads supplier invoices (PDFs, scans, photos) with AI, checks what was read, and registers the correct ones in the accounting system after a person confirms.

> **The AI reads, the code checks, a human decides.**

## How it works

1. **Upload** many invoices at once.
2. **The AI reads** each one and returns the printed values.
3. **The code checks** totals, tax, dates, handwriting, the supplier and duplicates, against the paper and the accounting system.
4. **You confirm**: register the ready ones in one click; fix the rest on a screen that shows what is wrong, what passed and what to do.
5. **Everything is recorded**: each invoice's history, and an activity log across all invoices.

![Confirm screen](docs/screenshots/04-confirm.png)

## Start

You need Docker.

```bash
cd app
cp .env.example .env
docker compose up --build
```

Open http://localhost:8000. The login form is filled in with the demo account (`clerk-001`) while running locally; press **Log in**.

By default the app replays saved AI answers for the 12 sample invoices in `samples/invoices/`, so it works without an API key. To read other invoices, set `LLM_PROVIDER=gemini` and `GEMINI_API_KEY` in `.env`.

| URL | What |
|---|---|
| http://localhost:8000 | The app |
| http://localhost:8080/health | The local accounting system's API |

Stop with `Ctrl+C`, or `docker compose down`. Add `-v` to delete the database and start empty.

## Demo

[docs/demo.md](docs/demo.md) walks through the app in 3 minutes, with the expected result and a screenshot for each step: upload 12 → register 8 → fix 2 → discard a duplicate → see what happened.

## Commands

Run inside the stack with `docker compose exec web python manage.py <command>`.

| Command | What it does |
|---|---|
| `process_folder <dir>` | Read and check every invoice in a folder, without the browser |
| `register_ready [--batch N] [--yes]` | List Ready invoices, ask, then register them |
| `reconcile` | Compare what was registered here with the accounting system. Read-only. Exit code 1 if anything differs |
| `usage_report [--recordings] [--per-month N]` | Tokens, seconds and cost per invoice, and monthly cost |
| `transcribe <file> [--provider P]` | Read one file with the AI and print its raw answer |
| `record_transcriptions <dir>` | Read files with the real AI and save the answers for replay |
| `run_worker [--once]` | The background reader (started by compose) |
| `ensure_user` | Create or update the login from `APP_USERNAME` and `APP_PASSWORD` (run at start-up) |

Check that the accounting API is up and behaving (safe to rerun; it resets that API's data):

```bash
./mock_api/smoke_test.sh
```

## Configuration

Set in `.env`. `.env.example` has working defaults for a local demo.

| Variable | Purpose |
|---|---|
| `APP_USERNAME`, `APP_PASSWORD` | The login, created or updated at start-up |
| `LOGIN_PREFILL` | `1` (default): fill the login form with that account while `DJANGO_DEBUG=1`. Never when debug is off |
| `DJANGO_DEBUG` | `1` for development. With `0`, `DJANGO_SECRET_KEY` is required |
| `DJANGO_SECRET_KEY` | Django signing key |
| `DJANGO_ALLOWED_HOSTS` | Comma-separated host names |
| `DATA_DIR` | Where the SQLite database and uploads live (`./data` locally, a volume in Docker) |
| `LLM_PROVIDER` | `replay` (saved answers, no key) or `gemini` |
| `LLM_MODEL` | Model name, e.g. `gemini-3.6-flash` |
| `GEMINI_API_KEY` | API key for `gemini` |
| `LLM_PRICE_INPUT_PER_MTOK`, `LLM_PRICE_OUTPUT_PER_MTOK` | USD per 1M tokens, used by `usage_report` (default 1.50 / 7.50) |
| `ACCOUNTING_API_URL` | Accounting API address |
| `ACCOUNTING_API_KEY` | Accounting API key |
| `ACCOUNTING_API_TIMEOUT` | Seconds to wait for the accounting API (default 10) |
| `WORKER_POLL_SECONDS` | How often the worker looks for new uploads (default 3) |

Never commit `.env`.

## Development

Without Docker, with [uv](https://docs.astral.sh/uv/):

```bash
uv sync
docker compose up -d accounting-api                        # the accounting API
uv run --env-file .env python src/manage.py migrate
uv run --env-file .env python src/manage.py ensure_user
uv run --env-file .env python src/manage.py runserver      # the app
uv run --env-file .env python src/manage.py run_worker     # the reader, in a second terminal
```

Tests and lint:

```bash
uv run pytest            # never calls a real AI; runs the accounting API in-process
uv run ruff check .
uv run ruff format --check .
```

## Docs

| Doc | What it answers |
|---|---|
| [docs/demo.md](docs/demo.md) | How to see it work in 3 minutes |
| [ARCHITECTURE.md](ARCHITECTURE.md) | Flow, layers, checks, statuses |
| [docs/production.md](docs/production.md) | Cost per invoice, time, limits, what breaks first |
| [docs/features/](docs/features/) | What each feature does |
| [docs/decisions/](docs/decisions/) | Why we chose X over Y |
| [docs/prototype/index.html](docs/prototype/index.html) | The clickable UI prototype (no server needed) |
| [AGENTS.md](AGENTS.md) | Rules for writing code here |
| [WORKFLOW.md](WORKFLOW.md) | How the project is built |
| [specs/ROADMAP.md](specs/ROADMAP.md) | Build order |
