# TASK-006c — Intake, Reading and Checking Pipeline

## Related Specification
specs/active/006-checks-and-status.md

## Objective
Connect upload → LLM → normalize → checks → status in services, run it from the worker, and add `process_folder` for the command line.

## Files Expected
src/apps/invoices/services/intake.py
src/apps/invoices/services/reading.py
src/apps/invoices/services/checking.py
src/apps/invoices/management/commands/run_worker.py
src/apps/invoices/management/commands/process_folder.py
src/apps/invoices/tests/test_pipeline.py

## Acceptance Criteria
- `TranscriptionError` → READ_FAILED with the reason.
- Accounting API outage → back to UPLOADED, retried on the next pass.
- `run_worker --once` reads every UPLOADED invoice.
- `process_folder samples/invoices/` with replay: 8 Ready, 08 and 09 Needs review, 07 and 10 Can't register.
- Tests, Ruff, Django checks and `docker compose up` pass.

## Do Not
- Edit `mock_api/accounting_api.py`.
- Call a real LLM in tests.
- Send anything to `POST /invoices` (SPEC-007).
