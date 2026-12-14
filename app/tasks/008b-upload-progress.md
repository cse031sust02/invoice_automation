# TASK-008b — Upload and Reading Progress

## Related Specification
specs/active/008-screens.md

## Objective
Upload many files into a batch and show live reading progress from a JSON endpoint.

## Files Expected
src/apps/invoices/forms.py
src/apps/invoices/serializers.py
src/apps/invoices/templates/invoices/upload.html
src/apps/invoices/templates/invoices/progress.html
src/apps/invoices/static/invoices/upload.js
src/apps/invoices/static/invoices/progress.js
src/config/api_v1.py
src/apps/invoices/tests/test_views_upload_progress.py

## Acceptance Criteria
- Upload of 3 samples → one batch, 3 Uploaded invoices, redirect to progress.
- `.txt`, > 15 MB, wrong content and empty form are refused with a message; nothing saved.
- Progress JSON before and after `run_worker --once`.
- Tests, Ruff and Django checks pass.

## Do Not
- Edit `mock_api/accounting_api.py`.
- Call a real LLM in tests.
- Read invoices in the web request: the worker does it.
