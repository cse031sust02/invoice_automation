# TASK-006b — Check Rules and Status Decision

## Related Specification
specs/active/006-checks-and-status.md

## Objective
Implement the 8 checks and the status decision as pure functions over a `NormalizedInvoice`.

## Files Expected
src/apps/invoices/rules/checks.py
src/apps/invoices/rules/partners.py
src/apps/invoices/tests/test_checks.py

## Acceptance Criteria
- Each check has a passing and a failing test, with outcome and message.
- Check 4 uses floor per tax code (75,840 at 8% → 6,067).
- Check 6 flags corrections by text, not by `near_field`; a receipt stamp passes.
- Check 7 matches by registration number, alias and name without legal forms; unknown → Can't register; conflict → Needs review.
- Check 8 flags registered invoices and the later of two identical uploads.
- Can't register wins over Needs review; no failures → Ready.
- No Django, database or network imports.
- Tests, Ruff and Django checks pass.

## Do Not
- Edit `mock_api/accounting_api.py`.
- Call a real LLM or the accounting API in these tests.
- Use any confidence value from the LLM.
