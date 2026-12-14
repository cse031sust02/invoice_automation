# ADR 004 — Swappable LLM Provider

## Status
Accepted

## Context
Gemini is the first choice: strong with Japanese and images, accepts PDFs, has a free tier. Models and prices change quickly, and tests must not call a paid API.

## Decision
One interface, `transcribe(pages) -> RawInvoice`, in `integrations/llm/`. Implementations:
- `gemini`: default
- `ollama`: a model on the user's own machine, with no usage limit or API cost
- `replay`: returns saved responses, for tests and demos without a key

`LLM_PROVIDER` and `LLM_MODEL` in `.env` choose the implementation. A new vendor is one new file.

## Reasons
- Business rules never depend on a vendor.
- Providers can be compared on the same sample invoices.
- The app runs without an API key in replay mode.

## Consequences
- The prompt and output schema live in one shared module.
- Vendor-specific features stay inside that vendor's file.
