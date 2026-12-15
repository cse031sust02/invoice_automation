# Submission

- **Name:** Talha Ibne Imam
- **Submission date (YYYY-MM-DD):** 2026-12-15
- **Hours actually spent:** Approximately 8–9 hours
- **Repository / how to run it:** [https://github.com/cse031sust02/invoice_automation.git](https://github.com/cse031sust02/invoice_automation.git)

To run the application:

```bash
cd app
cp .env.example .env
# Optional, for live reading with Gemini: edit .env now (see below)
docker compose up --build
```

**Demo and setup**

By default, the application replays saved AI responses for the 12 sample invoices, so it runs without an API key or live AI requests.

To read invoices with Gemini, edit `.env` after copying it and before running `docker compose up --build`: set `LLM_PROVIDER=gemini` and set `GEMINI_API_KEY` to the key sent by email (or your own). Ollama is also available as a local model option.

For security reasons, I have not included the Gemini API key in the Git repository. I will share the key separately by email.

A short walkthrough and screenshots are available in the repository at [`app/docs/demo.md`](https://github.com/cse031sust02/invoice_automation/blob/main/app/docs/demo.md).

## 1. Understanding the request

The client described a manual invoice-entry process that takes too much time, especially at month-end. There is also a risk of duplicate payments caused by typing mistakes.

I understood that the real problem is not just reading information from invoices. It is making invoice entry faster while keeping the accounting data accurate and preventing incorrect or duplicate registrations.

So I focused on building an end-to-end workflow:

1. Upload one or more invoices.
2. Use AI to read the invoice information.
3. Convert the extracted values into the accounting system's required format.
4. Run validation and duplicate checks.
5. Let a staff member review and approve anything that needs attention.
6. Register approved invoices through the existing accounting API.

My main goal was to avoid sending unverified AI output directly to the accounting system.

## 2. What you would have asked the client

| What you wanted to ask | The assumption you made | Why |
|---|---|---|
| How many invoices do you process each month? | A few hundred invoices per month. | This is enough to design a useful first version without building for a very large volume. |
| Who will use the application? | Accounting staff will upload and review invoices through a web interface. | The client described an existing accounting team and did not mention other user groups. |
| Should invoices be registered automatically? | A staff member must approve an invoice before registration. | Incorrect payments are a bigger risk than saving a few more seconds. |
| How should handwritten information be handled? | Handwritten changes should be flagged for manual review. | Handwriting can change important details such as dates or amounts. |
| What happens if the invoice total does not match the line items? | Stop automatic registration and ask the user to review it. | The application should not silently change financial values to make them match. |
| What happens if a supplier is not in the accounting system? | Do not register the invoice. Explain that the supplier needs to be added or matched first. | The API only accepts suppliers that already exist in its master data. |
| How should duplicate invoices be identified? | Use supplier and invoice number together. | The accounting API uses this combination to identify duplicates. |

## 3. Scoping decisions

I had around 8–9 hours, so I focused first on making the complete invoice-to-accounting workflow work rather than building a large application around it.

**What you built**

- Read the assignment and explored the accounting API and sample invoices.
- Used AI to prepare initial UI ideas and technical specifications.
- Built a web application, invoice-reading process and accounting API integration.
- Added invoice upload with processing status and a review screen.
- Used AI to extract invoice details and convert Japanese dates, amounts, tax rates and other values into the required format.
- Added eight validation checks covering required fields, dates, line totals, tax calculations, total amounts, handwritten changes, supplier matching and duplicate invoices.
- Added review, editing and explanation screens so users can understand why an invoice needs attention.
- Added invoice history and activity logs.
- Added `reconcile` and `usage_report` commands for checking registration records and usage.
- Added a single-command startup using Docker Compose.

**What you left out, and why**

- **Multi-user roles and permissions:** I kept a single demo login. User management was not necessary to demonstrate the main workflow.
- **A full background task queue:** I used a simple worker for this version. A proper queue system can be added when processing volume increases.
- **A wider AI model comparison:** I designed the integration so models can be switched easily. I initially chose Gemini because I had limited time to explore and compare different models for invoice reading, and its free tier was a quick way to get started. When I began testing more heavily, I encountered rate limits on the free tier. I then added Ollama so I could run more tests without depending on Gemini's usage limits. Both Gemini and Ollama are now available, along with saved-answer mode for repeatable testing.
- **Accuracy benchmarking:** I tested the sample invoices and reviewed incorrect results, but I did not have enough time to build a proper field-by-field accuracy measurement system.

## 4. Design and technology choices

The application follows this workflow:

```text
Invoice Upload
      |
      v
AI Invoice Reading
      |
      v
Convert and Normalize Values
      |
      v
Run Validation Checks
      |
      +-----------------------+
      |                       |
      v                       v
   Ready                 Needs Review
      |                       |
      v                       v
Human Approval          Human Correction
      |                       |
      +-----------+-----------+
                  |
                  v
        Accounting API
                  |
                  v
        Registration Result
```

If an invoice cannot be registered, the application explains the reason instead of silently ignoring it.

**AI and invoice reading**

I used Gemini for the initial invoice-reading implementation. It was a practical starting point because I could test it quickly using the free tier. I later added Ollama after encountering Gemini free-tier rate limits during heavier testing.

The integration is designed to make switching between models easier. I also included saved-answer mode, which replays responses for the 12 sample invoices. This allows me to test the rest of the application without repeatedly calling a live model.

I chose direct invoice reading with the model rather than building separate OCR templates for every supplier. The sample invoices have different layouts, and maintaining supplier-specific templates would take more time.

**Validation and business rules**

I kept financial calculations and format conversions in Python rather than asking the AI to calculate everything.

The application checks:

1. Required fields are present.
2. Dates are valid and correctly ordered.
3. Line amounts match the subtotal.
4. Tax is calculated correctly for each tax code.
5. Subtotal, tax and total match.
6. Handwritten changes are flagged for review.
7. The supplier exists in the accounting system.
8. The invoice is not a duplicate.

The accounting API recalculates totals from the line items, so I also validate the figures before sending the request.

**Technology choices**

- **Django:** Used for the web application and backend.
- **Python:** Used for validation, data conversion and API integration.
- **Gemini and Ollama:** Used for AI invoice reading, with saved-answer mode for repeatable tests.
- **SQLite:** Used for the application's local data storage.
- **Simple worker:** Used for invoice processing in this demo.

I chose Django templates with a small amount of JavaScript instead of React or Next.js because the main requirement was to build and demonstrate the complete workflow within the available time.

I also avoided adding PostgreSQL, Redis and Celery at this stage. They would be useful for a production deployment, but they were not necessary for this demonstration.

## 5. How you used AI, and how you checked it

**What you delegated to AI**

I used AI during development for initial UI ideas, technical specifications and coding.

I broke the work into smaller specifications and asked AI to implement them one at a time. I also used an `AGENTS.md` file to provide project instructions and keep the implementation aligned with the requirements.

Inside the application, AI is responsible for reading invoice information and identifying handwritten content. It does not make the final decision about whether an invoice should be registered.

**How you verified the output**

I reviewed the implementation after each specification and ran automated tests throughout development.

The project currently has 446 automated tests. These tests do not call a live AI model. Instead, they use controlled inputs and saved responses so the same scenarios can be tested repeatedly.

I also checked the 12 sample invoices against the expected results:

- 8 invoices were initially ready for registration.
- 2 invoices needed human review.
- 2 invoices could not be registered.

This helped me test the validation logic, review process and accounting API integration separately from live model availability.

**A case where the AI got it wrong**

Invoice 08 was a useful example.

It contained a handwritten note in red saying that the due date should be changed to 15 March. The note was written over the bank account details.

Gemini misread the handwriting as something related to a bank account change. The application correctly flagged the invoice because it contained a handwritten change, but the review screen initially presented the AI's interpretation as if it were confirmed information.

This exposed a problem in my own design: even when an invoice is flagged, the explanation shown to the user must not make an AI guess look like a fact.

I updated the review screen to clearly label this information as an AI interpretation and tell the user to check the original invoice.

The user can still approve an invoice without correcting the extracted date, so the risk is reduced but not completely removed. A better solution would show the relevant invoice area beside the extracted field and require explicit confirmation of important changes.

## 6. Integrating with the accounting system

I kept the accounting API unchanged and handled its requirements in the application before sending registration requests.

The main conversions and checks include:

- Convert dates into `YYYY-MM-DD` format, including Japanese Reiwa dates.
- Convert amounts into whole Japanese yen.
- Convert tax rates into the API's `T10` and `T08` tax codes.
- Match suppliers using their registration number, name or known aliases.
- Check for duplicates using supplier and invoice number.
- Check line totals, tax calculations and the final amount before registration.

The API does not provide an idempotency key. If a request times out, the application should check the accounting system before retrying, rather than risk registering the same invoice twice.

The mock API also stores records in memory. For that reason, I added application-side records and a reconciliation command to compare the application's records with the accounting system.

| Invoice | Result | How you handled it |
|---|---|---|
| 01–05 | Registered | All validation checks passed. |
| 06 | Registered | Matched the supplier using its alias, ヤマダ製作所. |
| 07 | Not registered | Detected as a duplicate of invoice 01. The application shows the existing invoice so the user can compare them. |
| 08 | Registered after review | Handwritten changes were flagged. The user could review the original and correct the due date to 15 March. |
| 09 | Registered after review | The invoice total differed from the line-item calculation by ¥1. The user could accept the invoice amount or reject it for clarification. |
| 10 | Not registered | Supplier was not found in the accounting system. The application explains that the supplier must be added or matched first. |
| 11 | Registered | Converted the Japanese Reiwa date into the required date format. |
| 12 | Registered | Converted the △30,000 discount into a negative line amount. |

## 7. Cost, limits, and risk in production

The following figures are rough estimates based on the current implementation and sample testing. Actual costs will depend on the selected model, usage and deployment setup.

- **Cost per invoice (and what makes it up):** Approximately $0.0135 per invoice with Gemini 3.8 Flash using the Gemini pricing assumptions in my estimate. This is based on a median of around 1,581 input tokens and 1,343 output tokens per invoice. Output tokens, including model thinking, account for most of the estimated cost. Ollama can reduce API usage costs, but it requires suitable server resources.

- **Monthly cost at 1,000 invoices per month:** Approximately $14 for AI usage, plus around $11–27 for server, storage and backups. This gives an estimated total of $25–41 per month, excluding human review and other operational costs.

- **Processing time per invoice:** The median processing time in my tests was around 11 seconds, with the slowest taking around 20 seconds. Validation and API registration take less than a second locally. With one worker, the theoretical processing capacity is around 300 invoices per hour based on the median time.

- **Where this breaks first:** The first practical limitation is likely to be model availability and rate limits, especially when using a free tier during month-end processing. After that, a single worker may become a bottleneck. SQLite would also become less suitable as the number of users and concurrent operations increases.

- **How you would find out if something was registered incorrectly:** I added activity history and a `reconcile` command to compare application records with the accounting system. This can help identify missing or inconsistent registrations. However, it cannot detect every AI reading mistake. For example, an incorrect invoice number that passes the validation checks and gets approved may still be registered incorrectly. Field-level accuracy checks and better human verification are important next steps.

I would not rely on a free AI tier for production. I would use a suitable paid model plan or a properly hosted local model, depending on accuracy, cost and infrastructure requirements.

Human review also has a cost. If around 15% of invoices need review and each review takes two minutes, that is about five hours of review time per 1,000 invoices. This is still much less than manually entering all 1,000 invoices at an estimated three minutes each, or around 50 hours.

## 8. What you would do with another 8 hours

1. **Improve extraction accuracy and human verification.** Add field-level accuracy checks, compare model results and show the original invoice area beside uncertain fields. This is my highest priority because an incorrect value can still pass basic validation.

2. **Improve processing reliability and scalability.** Replace the simple worker with a proper task queue, add multiple workers and move from SQLite to PostgreSQL. This would make the application more suitable for month-end processing and multiple users.

3. **Add user management and permissions.** Introduce roles for accounting staff and administrators, with clear approval and activity tracking. This would make the workflow more suitable for a real accounting team.