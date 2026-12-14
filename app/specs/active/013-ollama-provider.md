# SPEC-013 — Local Model Provider: Ollama

## Status
Active

## Goal
Read invoices with a model running on the user's own machine, with no usage limit, no API cost and no invoice data leaving the machine.

## User Story
As the person running the app,
I want to set `LLM_PROVIDER=ollama`
so that reading invoices does not depend on a paid or rate-limited service.

## Requirements
- A third provider, `ollama`, behind the same interface as `gemini` and `replay`, with the same prompt and JSON schema.
- Calls Ollama's `/api/chat` with the schema as `format`, temperature 0 and thinking off.
- Ollama takes images only, so every PDF page is rendered to a PNG, in order, and sent in one request. Photos are turned upright, and images larger than 1800 px on the long side are shrunk.
- An answer cut off by the context limit is a failure, not a partial invoice.
- Errors raise `TranscriptionError` with a reason that says what to do (start Ollama, pull the model).
- No automatic retry: a slow local read that failed once would block the queue again. **Read again** covers it.

| Variable | Default | Purpose |
|---|---|---|
| `LLM_MODEL` | none | A vision model that has been pulled, e.g. `qwen3.5:4b` |
| `OLLAMA_BASE_URL` | `http://localhost:11434` | Where Ollama listens. Compose points it at the host |
| `OLLAMA_TIMEOUT` | `1800` | Seconds to wait for one invoice |
| `OLLAMA_NUM_CTX` | `16384` | Context window, for the page images and the answer |

### Dependencies

| Package | Why |
|---|---|
| `pypdfium2` | Renders PDF pages. Ships its own binaries, so nothing to install on the system |
| `pillow` | Writes the page images, turns photos upright and shrinks large ones |

The HTTP call uses the standard library.

## API
None.

## Acceptance Criteria
Automated (no network, no model):
- [ ] The request carries the model, prompt, schema, temperature 0, thinking off and the context size.
- [ ] A two-page PDF is sent as two images in page order.
- [ ] A small image is sent unchanged; a large one is shrunk to 1800 px.
- [ ] A cut-off, empty or unreadable answer raises `TranscriptionError`.
- [ ] An unreachable server, a timeout and a missing model each raise `TranscriptionError` with a clear reason.
- [ ] `get_provider()` builds `ollama` from settings and refuses without `LLM_MODEL`.

By hand:
- [ ] `manage.py transcribe` reads a sample invoice with the local model.

## Security
- Invoice files go only to `OLLAMA_BASE_URL`.
- Listening on all interfaces (needed for Docker) lets other machines on the network use Ollama, which has no password.

## Out of Scope
- Running Ollama inside Docker Compose.
- Measuring the local model's accuracy against Gemini.
