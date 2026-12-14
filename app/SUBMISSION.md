# Submission

- Name: Talha Ibne Imam
- Submission date (YYYY-MM-DD): 2026-12-14
- Hours actually spent: [TODO]
- Repository / how to run it: [TODO: repository link]

To run it: `cd app && cp .env.example .env && docker compose up --build`, then open http://localhost:8000. You don't need an API key. By default the app uses saved Gemini answers for the 12 sample invoices. I added a 3-minute walk-through with screenshots in `app/docs/demo.md`.

## 1. Understanding the request

The client asked if AI can read their invoices and put them into the accounting system.

But the real trouble is that the staff type everything by hand, month-end means overtime, and one typo almost made them pay twice. So only reading the invoice is not enough. I tried to solve this: the staff should type much less, and a wrong or duplicate invoice should not get into the accounting system.

So my main idea is simple. The AI reads, the code checks, and a person decides.

## 2. What you would have asked the client

| What you wanted to ask | The assumption you made | Why |
|---|---|---|
| How do you want the app? A web app or something else? | A web app. The staff upload invoices there and register them to the accounting software from it. | Easy to use for the staff, nothing to install. |
| How many people will use it, and how many invoices? | A small team, a few hundred invoices a month, mostly at month-end. | The client only mentions the accounting staff. |
| How do the invoices come in? | Staff upload the files, many at once. | Simplest to start. Email can be added later. |
| Can we register automatically? | No. A person confirms first. Ready ones can be registered together with one click. | They almost paid twice. One click still saves most of the time. |
| If someone wrote a change by hand, which value is correct? | The person decides after looking at the original. | It could be agreed with the supplier, or just a note. We should not guess. |
| What if the total does not match the lines? | Show it to the person. They use the calculated total or ask the supplier. | We don't know which one the supplier means. |
| What if the supplier is not in the accounting system? | We can't register it. Show the reason, and check again after the supplier is added. | The API cannot create suppliers. |
| Is the same invoice number from the same supplier always a duplicate? | Yes. | The accounting system also treats it that way. |
| What if there is no unit on a line? | Use 式. | The API needs a unit. |

## 3. Scoping decisions

This is how I worked:

- I read the whole assignment very carefully.
- I ran the mock API to understand it.
- I thought about the UI/UX and made some mockup screens quickly with AI.
- I wrote the full requirements as specs, also with AI.
- I built the specs one by one with AI, and reviewed the output after each one.

For the order, I did the parts that can cause a wrong payment first, then the screens.

**What you built**

- Web app, background reader and the accounting API, all started with one command.
- AI reading, converting the values (令和 dates, ¥, △, tax codes), 8 checks and registration.
- Screens to upload, watch the reading, confirm, fix an invoice, and see why something can't be registered.
- Invoice list and activity log, so you can see what happened to each invoice.
- Two commands: `reconcile` (compare with the accounting system) and `usage_report` (tokens, time, cost).
- Notes on cost, limits and risks.

**What you left out, and why**

I left these out mainly because of the time limit.

- **Multiple users and roles.** A real app will have many users with different roles. For now there is one demo login.
- **A proper task queue.** Reading is heavy, so it already runs in the background, but with only one simple worker. A real app needs a queue and more workers.
- **More AI models.** I wanted to be able to switch the AI model easily, so it sits behind one interface. But only Gemini and the saved-answer mode are implemented.
- **Accuracy measurement.** I planned to compare the AI output with hand-checked answers, but cut it. I think this is the biggest gap.
- Email intake, adding suppliers, cloud deployment and CSV export. Nice to have, not needed to show it working.

## 4. Design and technology choices

```
Upload → AI reads → code converts values → 8 checks
                                              │
         Ready ─────────→ person confirms ──→ accounting API
         Needs review ──→ person fixes ─────→ checks again → accounting API
         Can't register → person sees why and what to do
```

An invoice is Ready only if all of these pass:

1. Required fields are there
2. Dates are valid
3. Lines add up to the subtotal
4. Tax is correct for each tax code
5. Subtotal + tax = total
6. No handwritten change
7. Supplier exists in the accounting system
8. It is not a duplicate

Checks 3 to 5 are important. The API calculates the totals again from the lines we send, so it never sees if the number printed on the paper is different. We have to check that ourselves.

| I chose | Instead of | Why |
|---|---|---|
| Gemini 3.6 Flash reading the file directly | OCR or `pdfplumber` with a template for each supplier | Every supplier has a different layout, many files are scans, and there is handwriting. |
| AI only copies the text, Python does the rest | AI converting and checking too | For money, the checks must give the same result every time and be testable. |
| Failed checks decide what needs review | The AI's confidence score | I don't trust the score. |
| A person confirms | Fully automatic | Last chance to catch a wrong reading. |
| Django templates with a little JavaScript | React / Next.js | The screens are simple. |
| SQLite and a simple worker | PostgreSQL, Celery, Redis | Enough for this volume and easy to run. |

For the LLM I used Gemini 3.6 Flash ([TODO: free tier or paid]). It reads Japanese invoices and images well and takes PDFs directly. The model can be changed in `.env`. Tests and the demo use saved answers, so they work without a key.

## 5. How you used AI, and how you checked it

**What you delegated to AI**

- Mockup screens, to fix the user flow before coding.
- Writing the requirements and specs.
- Coding, one spec at a time.
- In the app itself, the AI only reads the invoice and lists any handwriting.

I wrote the rules for the coding AI in `AGENTS.md`, and each spec had acceptance criteria that can be tested.

**How you verified the output**

- After every spec I ran it and checked the output before going to the next one.
- 433 automated tests. They don't call the real AI.
- For the invoices: the 8 checks, the person's confirmation, and an expected result I wrote down before building (8 ready, 2 need review, 2 can't register).

I have not measured the accuracy field by field, so I can't say how accurate it is.

**A case where the AI got it wrong**

Invoice 08 has a note in red ink: "→ 3/15 に変更". It changes the due date to 15 March. The note is written over the bank account line. Gemini read it as "3456 5 に変更" and said it changes the bank account number. Both were wrong.

The app still stopped the invoice, because any handwritten change goes to a person. But the review screen showed the AI's wrong explanation like it was true, and the demo script said the same, so following it registered the old date. I fixed both. The screen now says it is only the AI's guess and to check the original. A user can still tick the box without changing the date, so the risk is lower but not gone.

The coding AI also had problems. It often made things more complicated than needed, or built things I did not ask for yet, so I had to review and cut them. Also, the first invoice and log pages it made were not easy to understand, for example what exactly was wrong with an invoice.

## 6. Integrating with the accounting system

| Constraint | How I handled it |
|---|---|
| Dates must be `YYYY-MM-DD`, amounts whole yen | Converted in code, including 令和 dates and △ minus amounts |
| Needs tax codes, not rates | 10% → T10, 8% → T08 |
| Supplier must be in its list | Match by registration number, then by name or alias |
| Refuses duplicates | Check the same upload, our records and the accounting system before sending |
| No idempotency key | After a timeout, look for the invoice first, then send again |
| Keeps data only in memory | We keep our own record, and `reconcile` shows any difference |

| Invoice | Result | How you handled it |
|---|---|---|
| 01–05 | Registered | All checks passed |
| 06 | Registered | Supplier name is written as an alias (ヤマダ製作所) |
| 07 | Not registered | Same invoice as 01. The user sees both side by side and discards it |
| 08 | Registered after review | Due date changed by hand. The user sets it to 3/15 and approves |
| 09 | Registered after review | Total is ¥1 more than the lines. The user takes ¥147,496, or rejects and asks the supplier |
| 10 | Not registered | Supplier is not in the accounting system. "Check again" after it is added |
| 11 | Registered | 令和 dates converted |
| 12 | Registered | Discount △30,000 sent as a minus line |

## 7. Cost, limits, and risk in production

- **Cost per invoice** (and what makes it up): about $0.0167 for the AI. I counted the tokens of 12 real readings (median 1,581 in, 1,460 out) and used the 2027 price, $1.50 / $7.50 per million tokens. Until the end of 2026 it is half. Output tokens, including the model's thinking, are 87% of the cost.
- **Monthly cost at 1,000 invoices per month**: about $17 for AI, and maybe $11–27 for a small server, storage and backups. The people's time matters more. If 15% of invoices need 2 minutes each, that is about 5 hours a month, compared to about 50 hours of typing everything.
- **Processing time per invoice**: median 31 seconds for the AI, slowest 67. Checks and registration take less than a second locally. One worker can read about 115 invoices an hour.
- **Where this breaks first**: first the free tier limit (about 20 requests a day, and data may be used by Google), so real use needs a paid plan. Then the single worker at month-end. Then SQLite when there are more workers and users.
- **How you would find out if something was registered incorrectly**: `reconcile` compares our records with the accounting system and can run every night. Every invoice also has a history of what the AI read, what was corrected and by whom. But if the AI misreads something that passes all checks, like one digit of the invoice number, and the person confirms it, these will not catch it. That is why accuracy is first on my list below.

## 8. What you would do with another 8 hours

1. **Measure accuracy and handle handwriting better.** Check all fields by hand, compare different models, and show the handwritten part of the image on the review screen. This is first because it can cause a wrong payment.
2. **Users and roles.** Separate accounts, and different rights for entering and approving.
3. **Better background processing.** A task queue, more workers and PostgreSQL. This is last because one worker is enough for 1,000 invoices spread over a month.
