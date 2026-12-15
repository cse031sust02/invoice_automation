# SPEC-009 — Fix an Invoice: Review, Correct, Approve, Reject

## Status
Completed

## Goal
A clerk resolves a Needs review invoice in one screen: see the problem in one sentence, compare with the original, correct values, and approve or reject it, with every change on record.

## User Story
As an accounting clerk,
I want to correct what the AI read and decide on what the checks flagged, next to the original
so that unusual invoices still get registered correctly, and every decision is traceable to me.

## Requirements

Split into two tasks, built in order:

| Task | What |
|---|---|
| [TASK-009a](../../tasks/009a-corrections-service.md) | Corrections model, reviews (handwriting, supplier choice), save + recheck, approve, reject |
| [TASK-009b](../../tasks/009b-fix-screen.md) | The fix screen (prototype `review.html`) |

### Principle
**Approving does not skip checks.** The clerk changes values or answers a specific question; then all 8 checks run again on the confirmed values. Only two things are decided by a person instead of a check, and both are recorded with their name:

| Decision | Replaces | Recorded as |
|---|---|---|
| "I checked the handwritten change against the original" | Check 6 failing | `handwriting_checked_by` |
| Choosing the supplier when the registration number and name disagree | Check 7 Needs review | `supplier_chosen` (partner code) + who |

Arithmetic (checks 3–5) is never overridden: the accounting system recalculates totals and would refuse them. The clerk either corrects the values to match the paper's intent, or rejects the invoice.

### Which invoices can be edited
READY and NEEDS_REVIEW. Other statuses keep the read-only page from SPEC-008 (Can't register gets its own screen in SPEC-010).

### Model: `Correction`
`invoice`, `field` (e.g. `due_date`, `lines[1].amount`), `old_value`, `new_value`, `actor`, `created_at`. One row per changed field. The LLM's original answer stays untouched in `Extraction`; `Invoice.data` holds the corrected values. Corrections also feed the accuracy evaluation (SPEC-011).

`Invoice` gains `reviews` (JSON): `{"handwriting_checked_by": "demo", "supplier_chosen": {"code": "P-1003", "by": "demo"}}`. Cleared when the invoice is read again.

### Services (`services/review.py`)
- `save_corrections(invoice, values, actor, reviews)`: validates, writes `Correction` rows for changed fields only, updates `data` and `invoice_number`, stores reviews, then `check_invoice()` with the clerk as actor. Returns the new status.
- `approve(invoice, values, actor, reviews)`: `save_corrections()`, then if the invoice is READY, `register_invoices([invoice], actor)`. If not, nothing is sent and the remaining failures are shown.
- `reject(invoice, actor, reason)`: reason required; status → REJECTED with "Rejected by demo: <reason>". Final.

### Rules changes (`rules/checks.py`, pure)
- `run_checks(..., reviews)`: check 6 passes when `handwriting_checked_by` is set ("Handwritten change checked by demo"); check 7 uses `supplier_chosen` when that partner exists in the master ("Chosen by demo: 東京フーズ株式会社").
- A new correction after a handwriting review keeps the review (the clerk is editing the same invoice); reading again clears it.

### Fix screen (`GET/POST /invoices/<id>/` for editable invoices)
Following the prototype:
- **Header**: invoice number, status chip, supplier · total · file name; back link.
- **Left**: the original, with the zoom viewer (SPEC-008).
- **"Check here" panel**: one card per failed check, in plain words, with the action that fixes it:
  - Handwriting: the marks as read, what they say, and a checkbox "I checked the handwritten change against the original". The field it seems to change is highlighted when known.
  - Total / subtotal / tax: printed vs calculated, the difference, and **Use calculated value** (fills the field), or reject.
  - Required field / could not read: the field is highlighted and focused.
  - Supplier conflict: a dropdown of partners.
- **Automatic checks**: "6 of 8 passed" with ✓/✕ per check.
- **Invoice details form**: supplier, registration no., invoice no., issue and due dates (date pickers), lines (description, qty, unit, unit price, amount, tax 10 %/8 %; add and remove lines), subtotal, tax, total. Calculated subtotal/tax/total shown live next to the printed ones (JS, display only; the server decides).
- **Buttons**: **Save & check again**, **Approve & register** (disabled with a hint until the questions are answered), **Reject** (asks for a reason).
- After approve or reject: go **back to the list**, with a message saying what happened and how many still need review.

## API
`GET /invoices/<id>/`, `POST /invoices/<id>/` (`action` = `save` | `approve`), `POST /invoices/<id>/reject/`.

## Acceptance Criteria
- [x] Saving writes one `Correction` per changed field with old and new value and the clerk's name; unchanged fields write nothing; `Extraction` is unchanged.
- [x] Invalid input (bad date, decimal amount, missing amount, unknown tax code, no lines) is refused with field messages and changes nothing.
- [x] After saving, all 8 checks run again and the status follows them.
- [x] Invoice 08: set due date 2026-03-15 and tick the handwriting check → Ready; **Approve & register** registers it with due date 2026-03-15.
- [x] Invoice 08 without the tick stays Needs review and nothing is sent.
- [x] Invoice 09: **Use calculated value** for the total (¥147,496) → Ready → registered for ¥147,496; the correction is on record.
- [x] Invoice 09 cannot be approved with the printed total ¥147,497: still Needs review, nothing sent.
- [x] Supplier conflict resolved by choosing a partner → check 7 passes, naming the clerk.
- [x] Reject requires a reason, sets REJECTED with actor and reason, and is final.
- [x] Changing the invoice number to one already registered makes it Can't register (check 8), not Ready.
- [x] Registered, Rejected, Can't register and Read failed invoices show the read-only page; POSTs to them are refused.
- [x] After approve/reject the clerk lands on the next Needs review invoice.
- [x] If the accounting system can't be reached while saving, nothing is saved (the checks must run).
- [x] The screen says what is wrong, what passed and what is left: a summary with the number of things to fix, one card per problem (what's wrong, printed vs calculated with the difference, how to fix, a live To fix / Looks fixed / Answered badge), failed checks first and passed ones folded, ✓ or "off by ¥N" per total.

By hand:
- [x] Browser walk-through (headless Chrome): 08 date + tick → registered with due date 2026-03-15, lands on 09; 09 **Use calculated total** → registered for ¥147,496; adding and removing a line updates the calculated totals; no JavaScript errors.

## Security
- Login and CSRF as everywhere. Only editable statuses accept POSTs.
- Corrections and reviews always carry the logged-in username.

## Out of Scope
- Can't register screens and "Check again" for a new supplier (SPEC-010).
- Undoing a registration.
- Drawing on or annotating the original.
