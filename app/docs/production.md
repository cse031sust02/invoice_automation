# Running It for Real: Cost, Time, Limits

What the app costs per invoice, how long an invoice takes, what breaks first as volume grows, and how a wrong registration would be noticed. Numbers are measured where possible. Where a number is an estimate, it says so.

All figures can be reproduced:

```bash
docker compose exec web python manage.py usage_report --recordings    # the 12 recorded real readings
docker compose exec web python manage.py usage_report                 # readings stored in the database
docker compose exec web python manage.py usage_report --per-month 5000
```

## Cost per Invoice

### AI reading (measured)

Each invoice is read once by Gemini 3.8 Flash. The 12 sample invoices were read through the real API and their token counts recorded:

| | Median | Slowest / largest |
|---|---|---|
| Tokens in (prompt + file) | 1,581 | 1,581 |
| Tokens out (answer + thinking) | 1,343 | 3,061 |
| Seconds | 10.5 | 20.0 |

Output tokens include the model's thinking tokens, which are billed as output. They are **84% of the cost**. Invoices 02 and 03 used the most (2,600–3,100 output tokens) and cost the most.

Listed price for Gemini 3.8 Flash, paid tier, standard (non-batch) requests, per 1M tokens:

| Period | Input | Output |
|---|---|---|
| Until 2026-12-31 | $0.75 | $3.75 |
| From 2027-01-01 | $1.50 | $7.50 |

Source: third-party price lists ([aipricing.guru](https://www.aipricing.guru/models/gemini-3-8-flash/), [layer3labs.io](https://www.layer3labs.io/guides/gemini-3-8-flash-pricing)), checked 2026-12-15. **Confirm on Google's own pricing page before relying on it.**

The app's defaults use the **2027 price**, so estimates stay valid next year:

| | At 2027 price (default) | At 2026 price |
|---|---|---|
| Average per invoice | **$0.0135** | $0.0068 |
| Most expensive sample | $0.0245 | $0.0122 |
| 1,000 invoices a month | **$13.53** | $6.77 |

Prices are settings (`LLM_PRICE_INPUT_PER_MTOK`, `LLM_PRICE_OUTPUT_PER_MTOK`); the report recomputes with whatever is set.

Batch requests cost half, but answers can take up to a day. Clerks expect to see results within minutes of uploading, so the app uses standard requests.

### Other running costs (estimates)

| Item | Monthly | Reasoning |
|---|---|---|
| Hosting | $10–25 | One small VM (2 vCPU, 2–4 GB) runs `web` and `worker`. Load is tiny: a few requests per invoice. |
| Storage | < $1 | About 200 KB per file plus database rows; 1,000 invoices ≈ 0.2 GB a month. |
| Backups | ~$1 | Nightly database and uploads copy to object storage. |

### The cost that matters most: people's time (estimate)

AI and hosting together come to about $25–40 a month at 1,000 invoices. A person's time is far larger:

- A **Ready** invoice takes a few seconds: the clerk looks at the confirm list and presses Register once for the whole batch.
- A **Needs review** invoice takes 1–2 minutes: open it, compare with the file, correct a value or confirm handwriting, approve.
- A **Can't register** invoice takes 1–3 minutes: decide whether it is a real duplicate, or ask for a missing supplier to be added.

In the 12 samples, 4 needed a person (33%). The samples were chosen to include problems, so real rates should be lower. At 1,000 invoices with 15% needing a person at ~2 minutes each, that is **about 5 hours a month**. Retyping 1,000 invoices by hand at ~3 minutes each is about 50 hours.

The correction history (`Correction`) shows which fields people fix most. That is the number to watch: it shows where reading is weak and where clerk time goes.

## Time per Invoice

| Step | Time | Measured how |
|---|---|---|
| Upload | < 1 s | Local |
| Waiting in the queue | 0 to N × 11 s | One reader; see below |
| AI reading | median **11 s**, slowest **20 s** | 12 real readings |
| Checks | ~3 ms + two accounting API calls | Test run against the local accounting API |
| Registration | ~6 ms + one API call | Same |
| Human confirmation | seconds to minutes | See above |

The worker reads **one invoice at a time**. The 12 samples take a little over 2 minutes in total (the sum of the 12 reading times). That is about 300 invoices an hour, or 1,000 invoices in roughly 3 hours of reading, spread across a month. This is enough for 1,000 a month but not for a 1,000-invoice batch on the last day of the month.

Over a real network, each accounting API call adds tens to hundreds of milliseconds. That is still small next to reading.

## Where It Breaks First

In the order they would be hit as use grows:

1. **The free tier of the AI API.** Its daily request limit is small (about 20 a day with Gemini 3.6 Flash, used earlier), and Google may use free-tier data to improve its products. Invoices contain supplier and pricing data, so **a paid tier is required** before real use. When a limit is hit, the app pauses reading and resumes by itself; nothing is lost, but nothing is read either.
2. **One reader at a time.** Throughput is about 300 invoices an hour. A month-end peak queues up. The fix is several workers. Today the worker assumes it is alone: it takes the next invoice without a claim, and at start-up puts every invoice left in Reading back in the queue. Several workers need each read claimed with the same conditional update the app already uses for registration (UPLOADED → READING only if still UPLOADED), and the start-up reset limited to readings older than a timeout.
3. **SQLite allows one writer.** Fine for one web process and one worker. With several workers and clerks, writes start waiting. Moving to Postgres needs no code change beyond the database setting.
4. **Supplier list changes.** A new supplier not yet in the accounting system shows up as Can't register until someone adds it; then **Check again** registers it. This is correct behaviour, but it puts work on people if suppliers are added often.
5. **Changes in reading quality.** A new model version, a prompt change or a new invoice layout can make reading worse without any error. The checks catch wrong totals, but not a misread invoice number that is still a valid number. The 12 recorded readings are kept as a fixed test set, and the correction rate per field should be watched after any change.
6. **The accounting API has no idempotency key.** If an answer is lost (a timeout after the invoice was accepted), sending again would create a duplicate. The app never resends blindly: it looks the invoice up first, and resolves stuck registrations at start-up by lookup only. This works because partner + invoice number is unique. An idempotency key on the API side would make it simpler and safer.

## How a Wrong Registration Would Be Noticed

Before it happens:

- **Checks**: totals, tax, dates, supplier and duplicates are checked by code against the paper and the accounting system before anything is sent.
- **A person confirms**: nothing is sent without a person pressing Register, and the confirm dialog lists exactly what will be sent.

After it happens:

- **Each invoice's timeline** ("What happened") shows what the AI read, every correction with the old and new value, every decision, every send and who did each.
- **The Activity log** lists everything that happened across all invoices, filterable by registered, corrected by a person, problem and rejected, and searchable by file name, invoice number or accounting ID.
- **`manage.py reconcile`** compares every invoice registered here with the accounting system's own list:

  ```
  Match: 8
  Everything registered here matches the accounting system.
  ```

  It reports invoices that are **in the accounting system but not here** (registered by someone else, or an answer that was lost), **here but not there**, and **different values** (partner, number, dates, subtotal, total, number of lines). It only reads. It exits with code 1 when anything differs and code 2 when the accounting system can't be reached, so it can run every night and raise an alert.

## What Would Change for Production

| Area | Now | For production |
|---|---|---|
| AI | Free tier possible | Paid tier, with the data-use terms of the paid tier |
| Reading | One worker | Several workers; queue alert when waiting > 15 min |
| Database | SQLite | Postgres, with nightly backups and a tested restore |
| Uploads | Docker volume | Object storage with a retention period |
| Secrets | `.env` file | A secret store; keys rotated |
| Users | One shared demo account | Personal accounts, so every action names a real person |
| Monitoring | Logs | Alerts on failed readings, AI pauses, stuck registrations and `reconcile` differences |
| Reconcile | Run by hand | Run nightly on a schedule |
| Accounting API | Lookup before resend | Idempotency key, if the API can add one |
