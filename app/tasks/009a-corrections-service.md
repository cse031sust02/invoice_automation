# TASK-009a — Corrections, Reviews, Approve and Reject

## Related Specification
specs/active/009-fix-invoice.md

## Objective
Record every correction and human decision, rerun the checks on the confirmed values, and approve (register) or reject an invoice.

## Files Expected
src/apps/invoices/models.py (Correction, Invoice.reviews) + migration
src/apps/invoices/rules/checks.py (reviews)
src/apps/invoices/services/review.py
src/apps/invoices/tests/test_review.py

## Acceptance Criteria
- One `Correction` per changed field; nothing for unchanged ones; `Extraction` untouched.
- Checks rerun after saving; handwriting review and supplier choice are honoured and named.
- 08 (date + handwriting tick) and 09 (calculated total) become Ready and register.
- 09 with the printed total cannot be approved.
- Reject needs a reason and is final.
- Tests, Ruff and Django checks pass.

## Do Not
- Edit `mock_api/accounting_api.py`.
- Call a real LLM in tests.
- Let any review skip checks 1–5 or 8.
