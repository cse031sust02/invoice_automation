# 3-Minute Demo

This demo uploads the 12 sample invoices, registers the 8 that are ready, fixes 2, deals with 2 that can't be registered, and shows the record of everything that happened. Each step lists what you should see. The screenshots were taken from a fresh run.

## Before you start

```bash
cd app
cp .env.example .env          # defaults work as they are
docker compose down -v        # optional: start from an empty database
docker compose up --build
```

Open http://localhost:8000.

The default `LLM_PROVIDER=replay` replays the AI's saved answers for the 12 samples, so no API key is needed and every run gives the same result. With `LLM_PROVIDER=gemini` and a key, the same steps read the files for real; expect about 10 seconds per invoice.

The accounting system keeps its data in memory. Start the demo from an empty database (`docker compose down -v`) so both sides begin empty.

## Steps

### 1. Log in (5 s)

The form is filled in with the demo account (local development only). Press **Log in**.

![Login](screenshots/01-login.png)

### 2. Upload the 12 samples (15 s)

**Upload invoices** → **Choose files** → select everything in `samples/invoices/` → **Upload and read 12 invoices**.

![Upload](screenshots/02-upload.png)

### 3. Watch them being read (20 s)

The reading page fills in as each invoice is read and checked. With replay it takes a few seconds.

**Expected:** *All 12 invoices read: 8 ready, 2 need review, 2 can't be registered.*

![Reading](screenshots/03-reading.png)

### 4. Confirm and register the 8 (20 s)

**See results & confirm.** Three groups:

| Group | Invoices | Why |
|---|---|---|
| Ready to register | 01–06, 11, 12 | Every check passed |
| Needs review | 08 | Handwritten change to the due date |
| | 09 | Printed total is ¥1 more than subtotal + tax |
| Can't register | 07 | Same invoice number as 01: a duplicate |
| | 10 | Supplier is not in the accounting system |

Nothing has been sent yet. Press **Register 8 invoices · ¥3,519,715**.

![Confirm](screenshots/04-confirm.png)

**Expected:** *8 invoices registered*, each with its accounting ID, `ACC-0001` to `ACC-0008`.

![Registered](screenshots/05-registered.png)

### 5. Fix invoice 08: handwriting (30 s)

Press **Fix the 2 invoices**. The fix screen shows the original on the left. On the right it shows what is wrong, what passed and what to do.

![Fix 08](screenshots/06-fix-08.png)

The red handwritten note reads **→ 3/15 に変更**: the due date changes from 25 February to 15 March. The note runs over the bank account line, and the AI misreads it as a change to the account number. That is why its reading is marked as not verified, and why any handwritten change goes to a person.

Set **Due date** to **2026-03-15**, tick **I checked the handwritten change against the original**, then **Approve & register**.

![08 answered](screenshots/07-fix-08-answered.png)

**Expected:** *TF-2026-0125 approved and registered in the accounting system as ACC-0009. 1 invoice still needs review.* You are back on **Invoices**.

### 6. Fix invoice 09: the total (30 s)

Open invoice 09 from **Invoices**. The total row shows the printed ¥147,497 against the calculated ¥147,496.

![Fix 09](screenshots/08-fix-09.png)

The paper is wrong by ¥1. Press **Use calculated total ¥147,496**: the badge changes to *Looks fixed*. Then **Approve & register**.

![09 fixed](screenshots/09-fix-09-filled.png)

**Expected:** *OSK-26-0128 approved and registered in the accounting system as ACC-0010.*

### 7. Deal with what can't be registered (30 s)

Open invoice 07 from **Invoices**. It is a second copy of invoice 01, which is already registered. Press **Discard duplicate**.

![07 duplicate](screenshots/10-cant-register-07.png)

**Expected:** *YM-2026-0107 discarded as a duplicate.* Now open invoice 10. Its supplier is not in the accounting system. Once someone adds it there, **Check again** registers it. Until then it waits; nothing is sent.

![10 supplier not found](screenshots/11-cant-register-10.png)

### 8. See where everything stands, and what happened (30 s)

**Invoices**: 10 registered, 1 rejected, 1 can't register.

![Invoices](screenshots/12-invoices.png)

Open invoice 09. The corrected total is marked with what the AI read, and **What happened** shows each step with who did it and when.

![Timeline](screenshots/13-timeline-09.png)

**Activity log**: everything across all invoices, newest first. Filter by *Registered*, *Corrections & decisions*, *Problems* or *Rejected*, or search by invoice number, file name or accounting ID.

![Activity log](screenshots/14-activity-log.png)

### 9. Optional: compare with the accounting system

```bash
docker compose exec web python manage.py reconcile
```

**Expected:**

```
Match: 10
Everything registered here matches the accounting system.
```

## Running it again

The accounting system now holds 10 invoices, so uploading the same files again finds them as duplicates. To repeat the demo from the start:

```bash
docker compose down -v && docker compose up
```
