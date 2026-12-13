# ADR 001 — Django Templates for the UI

## Status
Accepted

## Context
The app has seven screens. The interactive parts are small: checkboxes that update a total, a progress page that polls, and a choice that enables a button.

## Decision
Use Django templates with a little vanilla JavaScript. Add htmx only if needed. No React or Next.js.

## Reasons
- One language and one container for the web app.
- Every interaction in the prototype is a form, a link or a small script.
- Time goes to the checks, which matter more than UI polish.

## Consequences
- Less "app-like" feel. Acceptable for an internal tool.
- Revisit if the fix screen needs rich editing (for example, drawing on the image).
