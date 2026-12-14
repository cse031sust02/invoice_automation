# SPEC-010 — Can't Register Details, Activity Log and Invoice Timeline

## Status
Completed

## Goal
A clerk sees exactly why an invoice can't be registered and what can be done about it, and can look up what happened to any invoice in one log.

## User Story
As an accounting clerk,
I want a clear explanation and a next step for every invoice that is blocked, and a log of every invoice the app handled
so that nothing is paid twice, nothing gets stuck without a reason, and I can answer "what happened to this invoice?" in seconds.

## Requirements

Split into two tasks, built in order:

| Task | What |
|---|---|
| [TASK-010a](../../tasks/010a-cant-register-screen.md) | Can't register screen and its actions |
| [TASK-010b](../../tasks/010b-registration-log.md) | Activity log, each invoice's timeline, corrected values marked |

### Can't register screen (`GET /invoices/<id>/` for CANNOT_REGISTER)
Following the prototype `cant-register.html`, using the same layout as the fix screen: the original with the zoom viewer on the left, the explanation on the right. One sentence at the top in plain words, then a card for the reason.

**Duplicate (check 8).** "invoice_07.jpg is a second copy of YM-2026-0107. Registering it again would pay the supplier twice."
- Side by side: *This upload* and *Already have* (supplier, invoice number, issue date, total). *Already have* is either the earlier upload (with a link to it) or the record in the accounting system (with its accounting ID).
- To show this, check 8 stores what it matched: `duplicate_of` (text, as today) plus `duplicate_invoice_id` (our earlier upload) or `duplicate_accounting_id`.
- Actions:
  - **Discard duplicate**: status → REJECTED, reason "Duplicate of YM-2026-0107 (invoice_01.pdf, uploaded earlier), discarded by demo". Final.
  - **It's a different invoice**: for when the AI misread the number or supplier. Status → NEEDS_REVIEW, reason "demo: not a duplicate, correcting the values". This opens the fix screen (SPEC-009). The checks still decide: if the corrected values match the same invoice again, check 8 fails again.

**Supplier not in the accounting system (check 7).** "新星ロジスティクス株式会社 (registration number T9090009000909) is not a supplier in the accounting system yet."
- How to fix: ask the person who manages suppliers to add it, then **Check again**. The app never creates suppliers.
- **Check again**: reruns all 8 checks with the latest partner list; the status follows (Ready, Needs review or still Can't register), and the clerk is told the outcome.
- If the supplier name or number was simply misread: **Correct the values** (→ NEEDS_REVIEW, then the fix screen), same as above.

**Rejected by the accounting system at registration** (an error code after sending, e.g. `VALIDATION_ERROR`): show the error code and message, the values sent, **Check again** and **Correct the values**.

Every Can't register invoice also offers **Reject** with a reason, as in SPEC-009.

**Also can't register**: a short list of the other Can't register invoices under the card, with links, so the clerk can work through them.

### Two pages, two questions
- **Invoices** answers *where is each invoice now, and what needs me?* (one row per invoice, current status).
- **Activity log** answers *what happened, and who did it?* (one row per event, across all invoices).

### Invoice timeline ("What happened", on every invoice page)
One list, oldest first, built from the records already kept. It replaces the separate History and send-attempt panels:
- Uploaded (file, batch) → Read by AI (model, seconds) → Checked: Ready / needs review / can't register, with the reason.
- **Corrected *field*: old → new**, by the clerk (e.g. "Corrected Total: ¥147,497 → ¥147,496"); added and removed lines.
- **Decisions**: confirmed (or withdrew) the handwritten change; chose the supplier (partner code). Stored as `Decision` rows with time and actor; before, only the latest answer was kept, without a time.
- Checked again → Ready; opened for correction; sent to the accounting system (accepted / refused with code / no answer / looked up); Registered as ACC-…; Rejected with reason.
- Internal steps (Reading, Registering) are not shown separately. Colours: green registered, orange problem, blue a person's correction or decision, grey progress.

### Corrected values marked
- The read-only invoice page says "As read by AI · blue = corrected by a person" and, next to each corrected value: "corrected by demo · AI read ~~¥147,497~~". Added and removed lines are marked too.
- The fix screen shows "AI read …" under each field a person has changed.

### Activity log (`GET /log/`)
- One row per event, newest first: when, invoice (number, file, accounting ID, linked), what happened (title and detail), by (System or the clerk).
- Filters: Everything · Registered · Corrections & decisions · Problems · Rejected, each with its count.
- Search by invoice number, file name or accounting ID. 50 rows per page.
- The top navigation link is **Activity log**.

### Status changes
CANNOT_REGISTER → NEEDS_REVIEW (correct the values) and CANNOT_REGISTER → REJECTED (discard or reject) are already allowed by the status rules. Both are recorded with the clerk's name.

## API
- `GET /invoices/<id>/` (Can't register screen)
- `POST /invoices/<id>/check-again/`
- `POST /invoices/<id>/correct/` (→ Needs review, then the fix screen)
- `POST /invoices/<id>/discard/` (**Discard duplicate**)
- `POST /invoices/<id>/reject/` (exists; now also accepts Can't register invoices)
- `GET /log/?kind=…&q=…&page=…`

## Acceptance Criteria
- [x] 07 shows the duplicate card with *This upload* and *Already have* side by side, linking to the earlier upload (01) or showing its accounting ID once 01 is registered.
- [x] **Discard duplicate** sets REJECTED with the clerk's name and the duplicate in the reason; nothing is sent.
- [x] **It's a different invoice** moves 07 to Needs review and opens the fix screen; saving it unchanged puts it back to Can't register (check 8 still decides).
- [x] 10 shows the supplier card; **Check again** keeps it Can't register while the partner is missing, and moves it on once the partner list contains it (tested with a stubbed partner list).
- [x] An invoice the accounting system refused shows the error code and message.
- [x] Check again and Correct are refused for any status other than Can't register.
- [x] The activity log lists events newest first with invoice, what happened and who; filters, counts, search and paging work; internal steps are left out.
- [x] Invoice 09's timeline reads, in order: Uploaded, Read by AI, Checked: needs review, Corrected Total (¥147,497 → ¥147,496 by the clerk), Checked again → Ready, Sent, Registered as ACC-….
- [x] Handwriting confirmations, withdrawals and supplier choices are recorded with time and actor, once per change.
- [x] Registered invoices mark each corrected value with who corrected it and what the AI read; the fix screen shows what the AI read under changed fields.
- [x] Refused sends appear in the timeline and under Problems.
- [x] Browser walk-through: 07 discarded, 10 checked again; after fixing 08 and 09, 09's page and the activity log tell the story.

## Security
- Login and CSRF as everywhere. Only Can't register invoices accept these actions.
- Every action carries the logged-in username.

## Out of Scope
- Adding suppliers to the accounting system.
- Exporting the log (CSV).
- Undoing a correction from the timeline.
- Undoing a rejection or a registration.
