# TASK-009b — Fix Screen

## Related Specification
specs/active/009-fix-invoice.md

## Objective
Build the fix screen from the prototype: problem cards with actions, editable form, live calculated totals, approve and reject.

## Files Expected
src/apps/invoices/forms.py (invoice form + line formset)
src/apps/invoices/templates/invoices/fix.html
src/apps/invoices/static/invoices/fix.js
src/apps/invoices/views.py, urls.py
src/apps/invoices/tests/test_views_fix.py

## Acceptance Criteria
- Editable statuses show the fix screen; others the read-only page; POSTs to them refused.
- Invalid input shows field messages and saves nothing.
- Approve/reject lead to the next Needs review invoice.
- Tests, Ruff, Django checks and the browser walk-through (08 and 09) pass.

## Do Not
- Edit `mock_api/accounting_api.py`.
- Call a real LLM in tests.
- Decide anything in JavaScript: it only displays.
