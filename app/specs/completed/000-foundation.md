# SPEC-000 — Foundation Docs, Discovery and UI Prototype

## Status
Completed

## Goal
Agree on what to build and how, in writing, before any code.

## User Story
As the developer,
I want the rules, design and decisions written down first
so that every spec and every line of code can be checked against them.

## Requirements
- `AGENTS.md` with stack, layers, AI rules, commands, development rules and definition of done. `CLAUDE.md` points to it.
- `WORKFLOW.md`: the spec-driven process.
- `ARCHITECTURE.md`: services, flow, layers, checks, statuses, accounting API constraints.
- `README.md`: what it is, how to run it, where the docs are.
- `docs/discovery/`: sample invoices with expected results; open questions with assumptions.
- `docs/features/invoice-intake.md`: screens, rules, normalization, routes.
- `docs/decisions/`: an ADR for each choice that isn't obvious.
- `docs/prototype/`: static, clickable UI prototype.
- `specs/template.md`, `tasks/template.md`, `specs/ROADMAP.md`.

## API
None.

## Acceptance Criteria
- [x] `docs/prototype/index.html` opens from disk with no server, and every screen and link works.
- [x] Every sample invoice has an expected result, and the totals add up (8 registered = ¥3,519,715).
- [x] Every open question has an assumption and a reason.
- [x] Every ADR has Status, Context, Decision, Reasons and Consequences.
- [x] The roadmap lists every spec with a milestone and priority.
- [x] Docs are reviewed and approved; ADRs move from Proposed to Accepted.

## Security
- No API keys or `.env` in the repository.

## Out of Scope
- Application code, Docker files and dependencies (SPEC-001 onward).
