# ADR 005 — SQLite and a Simple Worker

## Status
Proposed

## Context
Reading an invoice takes several seconds, so it must run in the background. Volume is a few hundred invoices a month, and the app should start with one command.

## Decision
- SQLite in a Docker volume shared by `web` and `worker`.
- A management command (`run_worker`) picks up uploaded invoices and records progress in the database. The progress page polls a JSON endpoint.
- No Celery, Redis or PostgreSQL for now.

## Reasons
- Two fewer containers and no broker to configure.
- Progress is stored in the same table the UI reads.

## Consequences
- SQLite allows one writer at a time. Fine at this volume.
- At scale, move to PostgreSQL and a task queue. Only settings and the worker loop change.
