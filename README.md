# Invoice Automation

An AI-powered invoice processing application that extracts data from supplier invoices (PDFs, scans, and photos), validates the information, and registers approved invoices in an accounting system after human review.

## Quick Start

**Prerequisite:** Docker

```bash
git clone https://github.com/cse031sust02/invoice_automation.git
cd invoice_automation/app
cp .env.example .env
docker compose up --build
```

Open **http://localhost:8000** and click **Log in** (demo credentials are pre-filled).

## AI Modes

| Mode | Configuration | Purpose |
|---|---|---|
| Replay (default) | `LLM_PROVIDER=replay` | Test 12 sample invoices without live AI requests. |
| Gemini | `LLM_PROVIDER=gemini` | Live AI invoice extraction using Gemini. |
| Ollama | `LLM_PROVIDER=ollama` | Run a local AI model. |

To configure Gemini, Ollama, or switch providers, see the **Demo and Setup** section in [SUBMISSION.md](SUBMISSION.md) and the detailed [Application README](app/README.md).

## Documentation

- [SUBMISSION.md](SUBMISSION.md) – Approach, design decisions, verification, costs, and limitations.
- [Demo Walkthrough](app/docs/demo.md) – Walkthrough with screenshots.
- [Application README](app/README.md) – Detailed setup, configuration, and testing.
- [Architecture](app/ARCHITECTURE.md) – Application architecture and processing flow.
