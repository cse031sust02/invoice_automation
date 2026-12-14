# SPEC-006 — Checks and Status Decision

## Status
Completed

## Goal
Every uploaded invoice is read, normalized and checked in the background, and ends in exactly one status, decided only by deterministic checks.

## User Story
As an accounting clerk,
I want each invoice marked Ready, Needs review or Can't register, with the reason in one sentence
so that I only spend time on the invoices that need me, and nothing wrong is ever registered.

## Requirements

Split into three tasks, built in order:

| Task | What |
|---|---|
| [TASK-006a](../../tasks/006a-models-and-status.md) | Models, status transitions, status log |
| [TASK-006b](../../tasks/006b-check-rules.md) | The 8 checks and the status decision, as pure rules |
| [TASK-006c](../../tasks/006c-reading-pipeline.md) | Intake, reading and checking services, worker, `process_folder` command |

### Models (`apps/invoices/models.py`)

| Model | Fields | Why |
|---|---|---|
| `Batch` | `created_at` | One upload of many files |
| `Invoice` | `batch`, `file`, `original_filename`, `sha256`, `status`, `data` (JSON: current normalized values), `partner_code`, `invoice_number`, `accounting_id`, `read_error`, timestamps | One file. `data` is what gets checked and, later, edited and registered |
| `Extraction` | `invoice`, `provider`, `model`, `raw` (JSON), `input_tokens`, `output_tokens`, `duration_ms`, `created_at` | Every LLM answer, kept for audit and cost |
| `CheckResult` | `invoice`, `check`, `passed`, `outcome`, `message`, `details` (JSON) | Result of the latest check run. Replaced on every run |
| `StatusChange` | `invoice`, `from_status`, `to_status`, `actor` (`system` or a user), `reason`, `created_at` | The registration log. Never edited |

`partner_code` and `invoice_number` are copied out of `data` so duplicate lookups are one indexed query.

### Statuses
As in `ARCHITECTURE.md`. Every change goes through one service, `set_status(invoice, to, actor, reason)`, which refuses transitions not in this table and writes a `StatusChange`.

| From | Allowed to |
|---|---|
| UPLOADED | READING |
| READING | READY, NEEDS_REVIEW, CANNOT_REGISTER, READ_FAILED, UPLOADED (accounting API down, try later) |
| READY, NEEDS_REVIEW, CANNOT_REGISTER | READY, NEEDS_REVIEW, CANNOT_REGISTER (checks rerun), REGISTERED, REJECTED |
| READ_FAILED | UPLOADED (retry), REJECTED |
| REGISTERED, REJECTED | none |

REGISTERED is only set by the registration service (SPEC-007), and only from READY.

### Checks (`apps/invoices/rules/checks.py`)
Pure functions. Input: `NormalizedInvoice`, the partner master, and the invoices already registered or waiting (ours and the accounting system's). Output: one `CheckOutcome(check, passed, outcome, message, details)` per check.

| # | Check | Passes when | Fails as |
|---|---|---|---|
| 1 | Required fields | No normalization problems; supplier name or registration no.; invoice number; both dates; at least one line; every line has description, amount and tax code; subtotal; total; tax printed (total or breakdown) | Needs review |
| 2 | Dates | Due date ≥ issue date | Needs review |
| 3 | Lines = subtotal | Σ line amounts = printed subtotal | Needs review |
| 4 | Tax | For each tax code, floor(Σ amounts × rate) = printed tax for that code (if a breakdown is printed), and the sum = printed tax total (if printed) | Needs review |
| 5 | Total | Subtotal + calculated tax = printed total | Needs review |
| 6 | Handwriting | No handwritten mark that is a correction (text contains 変更, 訂正, 修正, →, ⇒) or that the LLM places on a field we send | Needs review |
| 7 | Supplier | Exactly one partner matches. Order: registration number; then name or alias (NFKC, spaces removed); then the same without legal forms (株式会社, 有限会社, 合同会社, (株), (有)) | Can't register if none. Needs review if the registration number and the name point to different partners, or the printed registration number is not the matched partner's |
| 8 | Duplicate | No other invoice with the same partner and invoice number is registered in the accounting system, or is Ready / Needs review / Registered with us and was uploaded earlier | Can't register |

- Tax is calculated in integers: `amount * 10 // 100`, `amount * 8 // 100`, the same rounding as the accounting API.
- Checks 3–5 run only when their inputs are present; otherwise check 1 already failed.
- Each failed check has a one-sentence message for the clerk, for example: "Printed total ¥147,497 is ¥1 more than subtotal + tax (¥147,496)."
- Marks that are not corrections (receipt stamps, "至急") pass check 6 and are listed as notes.

### Status decision
- Any failed check with outcome Can't register → **CANNOT_REGISTER**.
- Else any failed check → **NEEDS_REVIEW**.
- Else → **READY**.
- The reason written to the log is the first failed check's message, or "All checks passed".

### Pipeline
- `services/intake.py`: `create_batch(files)` saves files under `DATA_DIR/media/`, computes `sha256`, creates `UPLOADED` invoices.
- `services/reading.py`: `read_invoice(invoice)`: READING → transcribe → save `Extraction` → normalize → save `data` → `check_invoice()`. A `TranscriptionError` → READ_FAILED with the reason.
- `services/checking.py`: `check_invoice(invoice)`: loads partners and registered invoices from the accounting API, runs the checks, saves `CheckResult`s, sets the status. Reused by the fix screen and "Check again" later. If the accounting API is down, the invoice goes back to UPLOADED and is retried on the next worker pass.
- `run_worker`: each pass reads UPLOADED invoices oldest first, one at a time.
- `manage.py process_folder <folder>`: creates a batch from a folder, reads it in the foreground, and prints one line per invoice: file, status, reason.

## API
None (screens come in SPEC-008).

## Acceptance Criteria
- [x] `set_status()` writes a `StatusChange` for every allowed transition and raises for every transition not in the table.
- [x] Each of the 8 checks has a passing test and a failing test, with the expected outcome and message.
- [x] Check 4 uses the API's rounding: 75,840 at 8% → 6,067.
- [x] Check 6 flags a mark containing 変更 even when `near_field` is `other`, and passes a receipt stamp (`受領 1/20 経理`).
- [x] Check 7 matches by registration number, by alias (`ヤマダ製作所`) and without legal forms; fails as Can't register for an unknown supplier; and as Needs review when the registration number and the name disagree.
- [x] Check 8 fails for an invoice already in the accounting system, and for the later of two identical uploads in one batch, but not the earlier.
- [x] Status decision: Can't register wins over Needs review; no failures → Ready.
- [x] A `TranscriptionError` makes the invoice READ_FAILED with the reason; an accounting API outage puts it back to UPLOADED.
- [x] `run_worker --once` reads every UPLOADED invoice.
- [x] With the replay provider and the accounting API running in-process, `process_folder samples/invoices/` gives: **8 Ready** (01–06, 11, 12), **Needs review** 08 (handwriting) and 09 (total ¥1 off), **Can't register** 07 (duplicate of 01) and 10 (unknown supplier).
- [x] `makemigrations --check` is clean.

## Security
- Uploaded files are stored under `DATA_DIR/media/` with generated names; the original name is kept only as data.
- Only `.pdf`, `.jpg`, `.jpeg`, `.png` are accepted.

## Out of Scope
- Sending invoices to the accounting system (SPEC-007).
- Screens and the upload form (SPEC-008).
- Editing data and rerunning checks from the UI (SPEC-009).
- Parallel workers. One worker, one invoice at a time.
