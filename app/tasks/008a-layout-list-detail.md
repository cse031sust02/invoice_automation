# TASK-008a — Login, Layout, Invoices List and Invoice Detail

## Related Specification
specs/active/008-screens.md

## Objective
Give the app a logged-in layout in the prototype's style, a home page listing every invoice, and a read-only invoice detail page.

## Files Expected
src/apps/invoices/templates/invoices/base.html
src/apps/invoices/templates/invoices/list.html
src/apps/invoices/templates/invoices/detail.html
src/apps/invoices/templates/registration/login.html
src/apps/invoices/static/invoices/app.css
src/apps/invoices/management/commands/ensure_user.py
src/apps/invoices/views.py, urls.py, selectors.py
src/apps/invoices/tests/test_views_list_detail.py

## Acceptance Criteria
- Pages redirect to login when logged out; health stays public.
- `ensure_user` creates once, updates the password on a second run.
- List: counts per status, `?status=` filter, reason per invoice.
- Detail: values read, 8 check results, history; file view returns the file.
- Tests, Ruff and Django checks pass.

## Do Not
- Edit `mock_api/accounting_api.py`.
- Call a real LLM in tests.
- Add editing (SPEC-009).
