# ADR 002 — The AI Transcribes, the Code Decides

## Status
Accepted

## Context
LLMs read Japanese invoices well, but they also like to "help". They might convert a 令和 date wrong, round tax their own way, pick a supplier that looks close enough, or accept a handwritten change without saying so. Their confidence scores don't mean much. On an invoice, a quiet mistake becomes a wrong payment.

## Decision
The LLM only transcribes what's printed, as raw text, and lists handwritten marks separately. Plain Python does the rest: converting values, running the checks, and setting the status. If something is flagged, a person decides.

## Why use an LLM for reading?
We could use `pdfplumber` for text PDFs and OCR for scans. But both only give a block of text. Every supplier lays out invoices differently, so we'd need a template per supplier and a code change whenever a layout changes. OCR also can't tell handwriting from print. The LLM handles all of this with one prompt, and if it misreads something, the checks catch it.

If cost becomes a problem, we can extract text from PDFs in code and only use the LLM to label fields. For a high-volume supplier with a fixed layout, we can use a template instead. Neither changes the checks.

## Two examples
**Due date changed by hand (invoice_08).** The LLM returns the printed date (2026年2月25日) and lists the red-ink correction as a handwritten mark. It misreads "3/15" and attaches the mark to the bank account line, which the ink overlaps. The code does not trust that placement: any handwritten correction (変更, 訂正, →) sends the invoice to Needs review. A person picks the date.

**Total is ¥1 off (invoice_09).** The LLM copies the lines, tax and printed total. The code adds them up, gets ¥147,496, and sees ¥147,497 on the paper, so it goes to Needs review.

In both cases the LLM didn't flag anything. The code did.

## Why not let the LLM check too?
These checks decide whether money gets paid, so they need to be exact and explainable. Code gives the same result every time, can say exactly why something failed, and is easy to test. An LLM can be off by a yen, and its behavior can change when the model is updated.

The rules won't keep growing either. There are eight basic accounting checks (see [ARCHITECTURE.md](../../ARCHITECTURE.md#checks)), and they apply to every supplier. The part that keeps changing is reading new layouts, and that's the part we give to the LLM. A new rule, like a tax rate change, is one function and one test.

## Consequences
- The prompt must tell the model not to convert anything, and we test that on the samples.
- We write more normalization code, but it's the part we can test.
- Misreads show up as failed checks instead of slipping through.
- We can swap the model without touching business rules.
