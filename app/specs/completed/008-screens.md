# SPEC-008 — Screens: Invoices, Upload, Reading Progress, Confirm & Register

## Status
Completed

## Goal
A clerk can do the whole flow in the browser: upload many invoices, watch them being read, and register the correct ones with one confirmation.

## User Story
As an accounting clerk,
I want to upload this month's invoices, see which are ready, and register them in one click
so that month-end close no longer means typing every invoice by hand.

## Requirements

Split into three tasks, built in order:

| Task | What |
|---|---|
| [TASK-008a](../../tasks/008a-layout-list-detail.md) | Login, layout and styles, invoices list, invoice detail (read-only), file view |
| [TASK-008b](../../tasks/008b-upload-progress.md) | Upload form, reading progress page, progress JSON |
| [TASK-008c](../../tasks/008c-confirm-register.md) | Confirm dialog, register selected, result |

Screens follow the prototype (`docs/prototype/`): same layout, wording and colours. Django templates, one CSS file, a little vanilla JS (ADR 001). No CSS or JS framework.

### Who is the clerk
Registration needs a named person (SPEC-007), so every page needs a **login** (Django's built-in auth).
- `manage.py ensure_user` creates or updates a user from `APP_USERNAME` / `APP_PASSWORD`; `web` runs it at start-up if both are set. `.env.example` gets a demo pair.
- The logged-in username is the `actor` in the registration log.

### Pages

| Route | Screen | Notes |
|---|---|---|
| `GET /login/`, `POST /logout/` | Login | Django auth views, our template |
| `GET /` | Invoices | Cards: Needs review, Can't register, Registered (counts). Filter tabs `?status=`. Table: invoice no. + file, supplier, amount, status chip, one-line reason, action. Header: "Accounting system connected / unavailable" (from `system_status()`) and **Upload invoices** |
| `GET /upload/`, `POST /upload/` | Upload | Many files at once; drag and drop; remove before upload (JS). Server: PDF/JPG/PNG only, ≤ 15 MB each, ≤ 50 files. Creates a batch → redirect to progress |
| `GET /batches/<id>/` | Reading | One row per file: Waiting → AI reads → System checks → result chip + reason. Polls the JSON every 2 s. **Continue in background** (to `/`) and, when all done, **See results & confirm** |
| `GET /batches/<id>/confirm/` | Confirm | Three groups. *Ready*: ticked checkboxes, supplier, number, amount. *Needs review*: reason + **Fix →**. *Can't register*: reason + **Details**. Button **Register N invoices · ¥total** updates as boxes change (JS). **Not now** → `/` |
| `POST /batches/<id>/register/` | — | Registers the ticked Ready invoices of that batch via `register_invoices(actor=user)`, then redirects to the result |
| `GET /batches/<id>/confirm/?done=1` | Result | "N invoices registered · ¥total" with ACC ids, anything not sent with its reason, and what still needs a fix |
| `GET /invoices/<id>/` | Invoice detail | Original file beside the values read: header fields, lines, totals, the 8 check results (✓/✕ + message), handwriting notes, history. Read-only here; editing is SPEC-009 |
| `GET /invoices/<id>/file/` | — | The uploaded file, only for logged-in users |
| `GET /api/v1/batches/<id>/` | JSON | `{id, total, done, counts{ready, needs_review, cannot_register, read_failed, registered}, invoices[{id, filename, status, status_label, stage, invoice_number, supplier, amount, reason}]}` |

**Fix →** and **Details** link to the invoice detail page until SPEC-009 and SPEC-010 add their screens.

### Layers
- Views: HTTP only. Forms validate the upload. A DRF serializer shapes the progress JSON.
- Selectors: list with filters and counts, batch progress, invoice detail with checks and history.
- Services (existing): `create_batch`, `register_invoices`, `system_status`.
- Only ticked invoice ids that belong to the batch and are Ready are passed to the service; anything else is ignored.

### Progress feedback (added after the first walk-through)
Reading takes 7–60 s per invoice, one at a time. A clerk must always see that the system is working, which file it is on, and roughly how long is left.

- **Status line** at the top, always one of:
  - *Working* (animated): "Reading invoice_11.jpg — AI is reading · 14 s" or "… — checking totals, supplier and duplicates".
  - *Waiting to start*: files are queued but none is being read for more than 15 s: "Waiting for the reader to start. If this does not change, the worker may not be running."
  - *Done*: "All 12 invoices read" with the result counts.
- **Progress bar** with "4 of 12 done" and **time left**: average reading time of this batch's finished files × files left ("About 3 min left"), shown after the first file.
- **The current row** is highlighted, with a spinner and its step and seconds. **Queued rows** show "In queue · #2" in reading order, so nothing waiting looks finished.
- **Browser tab title** shows progress, e.g. "(4/12) Reading invoices", so a clerk in another tab can see it.
- Progress JSON adds: `current` (`id`, `filename`, `stage`, `seconds`), `queue_position` per invoice, `avg_seconds`, `eta_seconds`, `waiting_to_start`.

### Invoice preview on hover
- Hovering over (or focusing with the keyboard) an invoice's file name in the invoices list, reading and confirm tables shows a floating preview after 300 ms: images as a picture, PDFs in a small frame using the browser's PDF viewer. Clicking opens the invoice page.
- The preview loads only on hover, from the existing login-protected file view. No new dependency (no PDF-to-image conversion).
- On touch screens there is no hover; tapping opens the invoice page.

### Large viewer with zoom (added after the walk-through)
The hover preview is too small to read amounts and handwriting.
- The hover preview is larger: up to 560 px wide and 80 % of the window height.
- A **magnifier button** next to every file name (list, reading, confirm) and a click on the document on the invoice page open a **full-window viewer**:
  - Images: **+ / −**, **Fit**, **100 %**; mouse wheel zooms at the pointer; drag to move; double-click toggles Fit ↔ 200 %. Keys: `+`, `-`, `0` (fit), `Esc` (close).
  - PDFs: the browser's PDF viewer at full size, which has its own zoom and pages.
  - **Open in new tab** link to the file, and the file name in the header.
- No new dependency; one small script.

### AI usage limits (added after the first walk-through)
The free Gemini tier ran out mid-batch: the worker retried twice in 6 s and marked the rest **Read failed**. A rate limit is temporary, not a bad file.

- The Gemini provider raises `RateLimited(retry_after)` on a 429 straight away (no short retries). `retry_after` comes from Google's `RetryInfo` when given.
- The reading service puts the invoice back to **UPLOADED** ("AI usage limit reached; will try again at 13:42") and pauses the reader.
- `ReaderPause` (one row): `paused_until`, `reason`, `consecutive`. The worker reads nothing until `paused_until`. The wait is Google's delay in full (the daily free quota said 3 h 29 min); without one, 60 s doubling on each consecutive limit, at most 15 min. A successful reading clears the pause.
- Progress JSON adds `paused_until` and `pause_reason`; the reading page shows "Paused: AI usage limit reached. Trying again at 13:42." in the amber style, and `waiting_to_start` is false while paused.
- **Read again**: the invoice page of a **Read failed** invoice has a button (`POST /invoices/<id>/retry/`) that puts it back in the queue, so earlier failures can be recovered.

## API
`GET /api/v1/batches/<id>/` (login required)

## Acceptance Criteria
Automated (Django test client, replay provider, accounting API in-process):
- [x] Every page redirects to login when logged out; the progress JSON answers 403; `/api/v1/health/` stays public.
- [x] `ensure_user` creates the user once and updates the password on a second run.
- [x] Invoices list shows the right counts per status, filters by `?status=`, and shows each invoice's reason.
- [x] Upload of 3 sample files creates one batch with 3 Uploaded invoices and redirects to its progress page.
- [x] Upload refuses a `.txt` file, a file over 15 MB, and an empty form, with a message, and saves nothing.
- [x] Progress JSON reports counts and per-file status before and after `run_worker --once`.
- [x] Confirm page groups the 12 samples into 8 / 2 / 2, with the 8 ticked, and the button reads "Register 8 invoices · ¥3,519,715".
- [x] Registering 7 of the 8 (one unticked) registers exactly those 7, with the logged-in user as actor; the unticked one stays Ready.
- [x] Ids from another batch or of non-Ready invoices in the POST are ignored.
- [x] Register without CSRF token is refused.
- [x] Invoice detail shows the 8 check results and the history; the file view returns the file.
- [x] Progress JSON: while one file is reading, `current` names it with its stage and seconds, queued files have positions 1, 2, 3…, and finished files have none.
- [x] Progress JSON: `avg_seconds` and `eta_seconds` come from this batch's finished readings; both are `null` before the first one finishes.
- [x] Progress JSON: `waiting_to_start` is true only when files are queued, none is reading, and nothing changed for 15 s.
- [x] List, reading and confirm tables give each file name a preview link to its file, marked as an image or a PDF.
- [x] A Gemini 429 raises `RateLimited` without retrying, with Google's retry delay when present.
- [x] A rate limit puts the invoice back to Uploaded (not Read failed), pauses the reader, and the next worker pass reads nothing until the pause ends; then it is read normally and the pause is cleared.
- [x] Consecutive limits double the wait up to 15 min.
- [x] Progress JSON reports the pause, and `waiting_to_start` is false while paused.
- [x] **Read again** puts a Read failed invoice back in the queue; it is refused for any other status.
- [x] A provider's retry delay is waited in full (e.g. 3 h 29 min); only the doubling without a delay is capped at 15 min.
- [x] Every file name in the list, reading and confirm tables has a magnifier button for the large viewer; the invoice page's document opens it too.

By hand (screenshots in the review):
- [x] In Docker, log in, upload the 12 samples, watch progress, confirm, register 8. The accounting API lists 8 invoices.

## Security
- Login required everywhere except login and `/api/v1/health/`. CSRF on every POST.
- Uploaded files are served only through the login-protected view, never from a public media URL.
- Upload limits: type by extension and content start (`%PDF`, JPEG/PNG magic bytes), size, count.
- `APP_PASSWORD` only in `.env`; the demo value in `.env.example` is for local use.

## Out of Scope
- Editing, approving or rejecting an invoice (SPEC-009).
- Can't-register details and the registration log page (SPEC-010).
- Roles and permissions beyond "logged in". Mobile layout polish.
