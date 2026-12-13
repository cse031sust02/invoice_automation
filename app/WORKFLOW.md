# Workflow

This project is built spec-driven. AI helps explore options and write code; design decisions and the final review stay with us. No code is written until the design is agreed, written down, and turned into a spec with testable acceptance criteria.

## Steps

Step 1 happens once. Steps 2–6 repeat for every spec (step 4 only when a choice isn't obvious).

| # | Step | When | Output |
|---|------|------|--------|
| 1 | **Set the rules** | Once | `AGENTS.md` |
| 2 | **Discuss the design** | Every feature | An agreed design. For UI, a mockup first (`docs/prototype/`) |
| 3 | **Write a feature doc** | Every feature | `docs/features/*.md` |
| 4 | **Record decisions** | When a choice isn't obvious | `docs/decisions/*.md` |
| 5 | **Write the spec** | Every feature | `specs/active/NNN-*.md`, split into `tasks/` if large |
| 6 | **Build & verify** | Every feature | Tested code. Spec moves to `specs/completed/` |

## Rules of the process

- One spec at a time, in the order of `specs/ROADMAP.md`.
- A spec is approved before building starts, and again before it moves to `completed/`.
- Every acceptance criterion has a test. If a criterion can't be tested, rewrite it.
- Before approval: tests, Ruff, `manage.py check` and `docker compose up` all pass, and the diff is reviewed.

## Checking AI output

AI is used in two places, and each is checked differently.

| Where | How it is checked |
|---|---|
| Code written by a coding agent | Spec → tests → diff review |
| Invoice data read by the LLM at runtime | Deterministic checks, a human's confirmation, and an accuracy evaluation against hand-checked answers |

## Where everything lives

```
app/
├── AGENTS.md            # rules for every coding session
├── ARCHITECTURE.md      # flow, layers, checks, statuses
├── docs/
│   ├── discovery/       # sample invoices, open questions
│   ├── features/        # what each feature does
│   ├── decisions/       # why we chose X over Y
│   └── prototype/       # clickable UI prototype
├── specs/               # ROADMAP.md, template.md, active/, completed/
├── tasks/               # agent-sized pieces of a spec
├── mock_api/            # local accounting API (do not edit)
└── src/                 # the code
```
