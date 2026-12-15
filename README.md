# Invoice Automation

Reads supplier invoices (PDFs, scans, photos) with AI, checks what was read, and registers the correct ones in the accounting system after a person confirms.

## Start

You need Docker.

```bash
cd app && cp .env.example .env && docker compose up --build
```

Open http://localhost:8000 and press **Log in** (the demo account is filled in). No API key is needed: by default the app replays saved AI answers for the sample invoices in [app/samples/invoices/](app/samples/invoices/).

## Read next

| Document | What it covers |
|---|---|
| [SUBMISSION.md](SUBMISSION.md) | Problem, decisions, verification, cost and risks |
| [app/docs/demo.md](app/docs/demo.md) | A 3-minute walkthrough with screenshots |
| [app/README.md](app/README.md) | Commands, configuration, local models and tests |
| [app/ARCHITECTURE.md](app/ARCHITECTURE.md) | Flow, layers, checks and statuses |
