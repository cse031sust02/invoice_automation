# TASK-008c — Confirm and Register

## Related Specification
specs/active/008-screens.md

## Objective
Show a batch's results grouped for confirmation and register the ticked Ready invoices as the logged-in user.

## Files Expected
src/apps/invoices/templates/invoices/confirm.html
src/apps/invoices/static/invoices/confirm.js
src/apps/invoices/views.py, urls.py
src/apps/invoices/tests/test_views_confirm.py

## Acceptance Criteria
- 12 samples → 8 / 2 / 2 groups, 8 ticked, "Register 8 invoices · ¥3,519,715".
- Registering 7 of 8 registers exactly those, actor = username; the 8th stays Ready.
- Foreign or non-Ready ids are ignored; no CSRF → refused.
- Result shows ACC ids and what still needs a fix.
- Tests, Ruff, Django checks and the Docker walk-through pass.

## Do Not
- Edit `mock_api/accounting_api.py`.
- Call a real LLM in tests.
- Register anything not ticked by the user.
