# TASK-006a — Models, Status Transitions and Status Log

## Related Specification
specs/active/006-checks-and-status.md

## Objective
Store batches, invoices, LLM answers, check results and every status change, and allow only the status transitions in the spec.

## Files Expected
src/apps/invoices/models.py
src/apps/invoices/migrations/0001_initial.py
src/apps/invoices/services/status.py
src/apps/invoices/selectors.py
src/apps/invoices/tests/test_status.py

## Acceptance Criteria
- Models `Batch`, `Invoice`, `Extraction`, `CheckResult`, `StatusChange` as in the spec.
- `set_status()` writes a `StatusChange` for every allowed transition and raises for every other one.
- `makemigrations --check` is clean.
- Tests, Ruff and Django checks pass.

## Do Not
- Edit `mock_api/accounting_api.py`.
- Call a real LLM in tests.
- Add registration (SPEC-007) or screens (SPEC-008).
