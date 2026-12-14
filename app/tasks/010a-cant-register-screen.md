# TASK-010a — Can't Register Screen

## Related Specification
specs/active/010-cant-register-and-log.md

## Objective
Explain why an invoice can't be registered and offer the actions that resolve it: discard a duplicate, check again, correct the values, reject.

## Files Expected
src/apps/invoices/rules/checks.py (duplicate details)
src/apps/invoices/services/checking.py (KnownInvoice refs)
src/apps/invoices/services/blocked.py (check_again, correct, discard)
src/apps/invoices/selectors.py (blocked details, other blocked invoices)
src/apps/invoices/templates/invoices/blocked.html
src/apps/invoices/views.py, urls.py
src/apps/invoices/tests/test_blocked.py

## Acceptance Criteria
- Duplicate, unknown supplier and refused-by-accounting each show their card and actions.
- Discard, check again and correct work as the spec says, recorded with the clerk's name.
- Actions refused for other statuses.
- Tests, Ruff and Django checks pass.

## Do Not
- Edit `mock_api/accounting_api.py`.
- Create suppliers in the accounting system.
- Let any action skip the checks.
