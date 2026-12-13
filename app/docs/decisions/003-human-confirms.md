# ADR 003 — A Human Confirms Before Registration

## Status
Proposed

## Context
The aim is to stop manual typing. Fully automatic registration would also remove the last chance to catch a misread that passes every check.

## Decision
Invoices that pass all checks become **Ready**. A confirmation dialog shows them with the total, and one click registers them. Invoices that need review are approved one by one.

## Reasons
- Keeps almost all of the time saving: one click per batch instead of typing every line.
- A human sees the total before it reaches the books.

## Consequences
- Not fully hands-off. Auto-registration for trusted suppliers can be added later.
