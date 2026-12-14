# TASK-010b — Activity Log and Invoice Timeline

## Related Specification
specs/active/010-cant-register-and-log.md

## Objective
Make the whole story of every invoice easy to follow: a timeline on each invoice, corrected values marked, and an activity log of everything that happened.

## Files Expected
src/apps/invoices/models.py (Decision) + migration
src/apps/invoices/services/review.py (record decisions)
src/apps/invoices/timeline.py (events from the records)
src/apps/invoices/templates/invoices/_timeline.html, _was.html, log.html, detail.html, fix.html, blocked.html, base.html
src/apps/invoices/views.py, urls.py
src/apps/invoices/tests/test_views_log.py

## Acceptance Criteria
- Every invoice page shows "What happened" in order, naming who did each step.
- Corrected values show what the AI read and who changed them.
- The activity log lists events with filters, search and paging.
- Tests, Ruff, Django checks and the browser walk-through pass.

## Do Not
- Edit `mock_api/accounting_api.py`.
- Show API keys or request headers anywhere.
- Change what is recorded about the AI's answer (`Extraction` stays untouched).
