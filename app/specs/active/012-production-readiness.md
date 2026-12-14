# SPEC-012 — Cost, Limits, README and Demo

## Status
Active

## Goal
Anyone can start the app with one command, see it work in a few minutes, and understand what it costs and where it breaks before relying on it.

## User Story
As the person deciding whether to run this for real,
I want measured costs, known limits and a short demo
so that I can judge it on numbers, not promises.

## Requirements

Split into three tasks, built in order:

| Task | What |
|---|---|
| [TASK-012a](../../tasks/012a-usage-and-reconcile.md) | `usage_report` and `reconcile` commands |
| [TASK-012b](../../tasks/012b-production-doc.md) | `docs/production.md`: cost, time, limits, risks |
| [TASK-012c](../../tasks/012c-readme-and-demo.md) | README for a first-time user, demo script, screenshots |

### Usage report (`manage.py usage_report`)
From the stored readings (`Extraction`: tokens in, tokens out, seconds), or from the 12 recorded real readings with `--recordings`:
- Per invoice: tokens in and out, seconds.
- Totals and medians; cost per invoice at the configured prices; monthly cost at 1,000 invoices (or `--per-month N`).
- Prices come from settings (`LLM_PRICE_INPUT_PER_MTOK`, `LLM_PRICE_OUTPUT_PER_MTOK`, USD), with defaults set to the provider's published price at the time of writing, dated in the doc. The report states the price it used.
- Output tokens include the model's reasoning tokens, which are billed as output. This is the larger part of the cost.

### Reconcile (`manage.py reconcile`)
How you find out if something was registered incorrectly, after the fact:
- Compares every invoice registered here with the accounting system's list: same accounting ID, partner, number, dates and amounts.
- Reports: matches; **in the accounting system but not here** (someone else registered it, or a lost answer); **here but not there**; **different values**.
- Read-only. Exit code 1 if anything differs, so it can run on a schedule and alert.

### Production document (`docs/production.md`)
Medium length, with the reasoning behind each number:
- **Cost per invoice**: LLM tokens (measured) × price; hosting; storage; and the cost that matters most, a person's minutes on Needs review invoices.
- **Monthly cost at 1,000 invoices.**
- **Processing time per invoice**: measured AI time (median and slowest), checks and registration time, and the queue (one reader at a time).
- **Where it breaks first**, in order: the LLM's free-tier daily limit (20 requests a day, so a paid tier is required); one reader at a time (throughput); SQLite with one writer; partner list changes; prompt or model changes affecting reading quality; the accounting API's lack of an idempotency key.
- **How a wrong registration would be noticed**: the checks before sending, the human confirmation, the timeline and activity log, `reconcile`, and correction rates per field.
- What would change for production: paid tier, Postgres, more readers, monitoring and alerts, backups, and keys in a secret store.

### README and demo
- README for a first-time user: what it does, one command to start, log in (pre-filled locally), a 3-minute walk-through, configuration, commands, tests, where the docs are.
- `docs/demo.md`: a 3-minute script, step by step, with the expected result at each step (upload 12 → 8 Ready, 2 Needs review, 2 Can't register → register 8 → fix 08 and 09 → discard 07 → 10 explained → activity log).
- Screenshots of each step in `docs/screenshots/`, taken from a fresh run with headless Chrome.

## API
None (management commands and documents).

## Acceptance Criteria
- [x] `usage_report --recordings` prints per-invoice tokens and seconds, medians, cost per invoice and monthly cost, naming the prices used.
- [x] `usage_report` works on the database's readings, and says so when there are none.
- [x] Prices can be changed by settings; the report recomputes.
- [x] `reconcile` reports matches, missing on either side and differing values, and exits 1 when anything differs (tested against the in-process accounting API).
- [x] `docs/production.md` answers cost per invoice, monthly cost at 1,000, time per invoice, where it breaks first and how wrong registrations are found, using the measured numbers.
- [x] The README lets a new person start the app and run the demo without other help.
- [x] `docs/demo.md` and the screenshots match the app as it is.
- [x] Tests, Ruff and Django checks pass.

## Security
- No API keys in documents, screenshots or reports.
- `reconcile` only reads.

## Out of Scope
- Accuracy evaluation (SPEC-011, cut).
- Recording the demo video (the script and screenshots are ready for it).
- Deploying to a cloud host.
