# TASK-012a — Usage Report and Reconcile

## Related Specification
specs/active/012-production-readiness.md

## Objective
Measure what reading costs and takes, and detect registrations that differ from the accounting system.

## Files Expected
src/config/settings.py (LLM prices)
src/apps/invoices/rules/usage.py (pure: medians, cost)
src/apps/invoices/management/commands/usage_report.py
src/apps/invoices/management/commands/reconcile.py
src/apps/invoices/tests/test_usage_reconcile.py

## Acceptance Criteria
- Usage from the database or the recordings; cost at configured prices; monthly estimate.
- Reconcile finds matches, missing on either side and differing values; exit code 1 on differences.
- Tests, Ruff and Django checks pass.

## Do Not
- Call a real LLM.
- Write to the accounting system from `reconcile`.
