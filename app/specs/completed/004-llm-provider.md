# SPEC-004 — LLM Provider Interface: Gemini + Replay

## Status
Completed

## Goal
Turn an invoice file into raw printed text, field by field, through one interface that can be backed by Gemini or by saved answers.

## User Story
As the developer,
I want one `transcribe(document)` call that returns what is printed on an invoice, unconverted
so that the rules can check it, tests run without a key, and the model can be swapped by configuration.

## Requirements

### Location
`src/integrations/llm/`

| File | What |
|---|---|
| `base.py` | `Document`, `Transcription`, `LLMProvider` protocol, `TranscriptionError` |
| `schema.py` | `RawInvoice` and its parts, the JSON schema sent to the model, `parse_raw_invoice()` |
| `prompt.py` | The one prompt, shared by every provider |
| `gemini.py` | Gemini provider |
| `replay.py` | Replay provider: saved answers, no network |
| `factory.py` | `get_provider()` from `LLM_PROVIDER` |
| `recordings/` | Saved answers: `<sha256 of file>.json` |

### Input
`Document(filename, mime_type, data: bytes)`. PDF, JPEG and PNG.

PDFs are sent to the model as they are, not converted to images: Gemini reads text and scanned PDFs, including multi-page ones. This removes the "PDF pages → images" step and its dependency. `ARCHITECTURE.md` is updated.

### Output: `RawInvoice`
Every value is the **printed text** (`str`) or `null` if not printed. Nothing is converted.

| Field | Example |
|---|---|
| `supplier_name` | `ヤマダ製作所` |
| `supplier_registration_no` | `T1010001000101` |
| `invoice_number` | `YM-2026-0122` |
| `issue_date`, `due_date` | `令和8年2月5日`, `2026/2/25` |
| `lines[]` | `description`, `quantity`, `unit`, `unit_price`, `amount`, `tax_rate` (`10%`, `8%`, `※`) |
| `subtotal`, `tax_total`, `total` | `¥168,000`, `△30,000` |
| `tax_breakdown[]` | `rate`, `taxable_amount`, `tax` (as printed, if printed) |
| `handwritten_marks[]` | `text`, `near_field` (one of the field names above, or `other`), `description` |

`Transcription` wraps it with `provider`, `model`, `input_tokens`, `output_tokens`, `duration_ms` and the raw response text, for the log and the cost estimate (SPEC-012).

### Prompt rules
- Copy text exactly as printed: keep `¥`, commas, `△`/`▲`, era dates and `%`.
- Do not convert, calculate, correct or infer. If something is not printed, return `null`.
- List lines from every page, in order.
- Report anything handwritten in `handwritten_marks`, with the field it is next to. Do not put handwritten values in the printed fields.
- No confidence scores.

### Providers

| Provider | Behaviour |
|---|---|
| `gemini` | `google-genai` SDK. JSON output constrained by the schema, temperature 0. Retries up to 3 times with backoff on rate limits (429) and server errors (5xx). Needs `GEMINI_API_KEY` and `LLM_MODEL` |
| `replay` | Looks up `recordings/<sha256>.json`. Unknown file → `TranscriptionError("no recording")` |

- Any failure (API error after retries, invalid JSON, wrong shape) raises `TranscriptionError` with a short reason. The invoice will become Read failed (SPEC-006).
- `get_provider()` refuses to build `gemini` without a key, with a clear message.
- Default model: `gemini-3.6-flash`, the newest Flash model with a free tier. Set in `.env.example`.

### Dependency

| Package | Why |
|---|---|
| `google-genai` | Google's official SDK: file upload, schema-constrained JSON output, token counts. Imported only in `gemini.py`, so replay and tests run without it being configured |

### Commands
- `manage.py transcribe <file>`: prints the `RawInvoice` JSON. For trying the prompt by hand.
- `manage.py record_transcriptions <folder>`: runs the configured real provider on every file and saves the answers to `recordings/`. Recordings are committed and reviewed like code.

### Samples
- The 12 sample invoices are copied into `samples/invoices/`, so the app, the recordings and the evaluation (SPEC-011) use one set.

## API
None.

## Acceptance Criteria
Automated (no network, no key):
- [x] `parse_raw_invoice()` accepts a valid answer and keeps every value as the printed string.
- [x] `parse_raw_invoice()` raises `TranscriptionError` for invalid JSON, a missing `lines` list or a non-string value.
- [x] The replay provider returns the saved `RawInvoice` for a known file and raises `TranscriptionError` for an unknown one.
- [x] The Gemini provider, with a fake SDK client, sends the prompt, the schema and the file with its MIME type, and returns a `Transcription` with token counts.
- [x] The Gemini provider retries a 429 / 5xx and then succeeds; a 400 is not retried; after 3 failures it raises `TranscriptionError`.
- [x] `get_provider()` returns the provider named by `LLM_PROVIDER`; `gemini` without a key raises `ImproperlyConfigured`.
- [x] There is a recording for each of the 12 samples, and each one parses.
- [x] The recordings keep raw values: invoice 11 has a 令和 date, invoice 12 has a `△` amount, invoice 08 has a handwritten mark near `due_date`.

By hand, with a key (recorded in the review):
- [x] `manage.py transcribe samples/invoices/invoice_02.pdf` returns all 26 lines from both pages.
- [x] `manage.py record_transcriptions samples/invoices/` creates the 12 recordings.

## Findings
- All 12 samples recorded with `gemini-3.6-flash`: 7–67 s and about 1,000–1,600 input / 1,000–4,900 output tokens per invoice (output includes thinking).
- Invoice 08: the handwritten due-date change is reported as a mark, but misread ("3456 5 に変更") and attached to the bank account (`near_field: other`). Gemini 3.7 and 3.8 Flash and a clearer prompt gave the same result. SPEC-006 must flag handwritten corrections by their text (変更, 訂正, →), not by `near_field`.

## Security
- `GEMINI_API_KEY` only from the environment; never logged or saved in recordings.
- Invoice files go only to the configured provider.
- Free-tier Gemini may use inputs to improve Google's products. Fine for these samples; a paid tier is needed for real supplier data. Noted for SPEC-012.

## Out of Scope
- Models, the worker job and statuses (SPEC-006).
- Normalization of the raw values (SPEC-005).
- Other vendors (one new file each, later).
- Image pre-processing (rotation, contrast).
