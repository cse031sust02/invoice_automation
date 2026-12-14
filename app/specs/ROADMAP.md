# Roadmap

Specs are built one at a time, in this order. Each is approved before it starts and before it is completed.

| Spec | What | Milestone | Priority |
|---|---|---|---|
| 000 | Foundation docs, discovery and UI prototype | M0 Plan | Must |
| 001 | Accounting API running locally in Docker | M1 Run | Must |
| 002 | Django project, settings, `docker compose up` | M1 Run | Must |
| 003 | Accounting API client (partners, invoices, error codes) | M1 Run | Must |
| 004 | LLM provider interface: Gemini + replay | M2 Engine | Must |
| 005 | Normalization rules (dates, 令和, ¥, △, units, tax codes) | M2 Engine | Must |
| 006 | Checks and status decision | M2 Engine | Must |
| 007 | Registration service and registration log | M2 Engine | Must |
| 008 | Invoices list, upload, reading progress, confirm & register | M3 Screens | Must |
| 009 | Fix an invoice (review, correct, approve, reject) | M3 Screens | Should |
| 010 | Can't register details, activity log, invoice timeline | M3 Screens | Should |
| 011 | Accuracy evaluation against hand-checked answers (cut) | M4 Proof | Should |
| 012 | Cost estimate, limits, README, demo | M4 Proof | Must |
| 013 | Local model provider (Ollama) | Added later | Could |

## Milestones

| Milestone | Done when |
|---|---|
| M0 Plan | Design agreed and written down. No code. |
| M1 Run | `docker compose up` starts the app and the accounting API, and they can talk. |
| M2 Engine | From the command line: 12 samples → 8 registered, 2 need review, 2 can't register. |
| M3 Screens | The same, through the UI. |
| M4 Proof | Measured accuracy, cost estimate and a demo. |

"Should" specs are cut first if time runs short: 010, then 009, then 011.

011 was cut to finish 012. Every correction is already stored next to what the AI read (`Correction`), so accuracy can be measured later from real use without changing the app.
