# Invoice Intake

Upload invoices, let AI read them, check the result, and register the correct ones after a human confirms.

Prototype: [docs/prototype/index.html](../prototype/index.html)

## User Flow

1. **Invoices**: the home page. Status cards (Needs review, Can't register, Registered) and a list of every invoice.
2. **Upload invoices**: drag in or choose many PDF/JPG/PNG files. Remove any before uploading.
3. **Reading**: live progress per file: Upload → AI reads → System checks → result. The user can leave; reading continues.
4. **Confirm & register**: results grouped in one dialog.
   - *Ready to register*: all ticked. Untick any to hold back. **Register N invoices · ¥total**.
   - *Needs review*: **Fix →** opens the fix screen.
   - *Can't register*: **Details** shows why.
   - **Not now**: nothing is sent. Ready invoices stay Ready.
5. **Fix an invoice**: original image beside the extracted data. The problem is explained in one sentence with the choices. Every field is editable; checks rerun on save. **Approve & register** or **Reject**.
6. **Can't register**:
   - Duplicate: shows the registered invoice it matches, field by field. **Discard duplicate**.
   - Unknown supplier: shows the printed name and registration number. **Check again** after staff add the supplier in the accounting system.
7. **Registration log**: everything handled, newest first. Registered (with ACC id), Waiting for review, or Not sent (with reason).

## Rules

- Nothing is registered without a human clicking **Register** or **Approve**.
- An invoice is Ready only if every check in [ARCHITECTURE.md](../../ARCHITECTURE.md#checks) passes.
- Handwriting next to a field we send → Needs review. Other marks (receipt stamps, notes) are ignored and noted.

## Normalization

| Printed | Sent to the accounting API |
|---|---|
| `2026年1月18日`, `2026/01/18` | `2026-01-18` |
| `令和8年2月5日` | `2026-02-05` (令和 N → 2018 + N) |
| `¥1,560,988` | `1560988` |
| `△30,000` or `▲30,000` | `-30000` |
| `10%` / `8%` | `T10` / `T08` |
| No unit | `式` |
| No quantity or unit price | `null` |

## Pages and Endpoints

| Route | Purpose |
|---|---|
| `GET /` | Invoices list |
| `GET /upload/`, `POST /upload/` | Choose files, create a batch |
| `GET /batches/<id>/` | Reading progress |
| `GET /api/v1/batches/<id>/` | Progress JSON (polled) |
| `GET /batches/<id>/confirm/` | Confirm dialog |
| `POST /batches/<id>/register/` | Register the selected Ready invoices |
| `GET /invoices/<id>/`, `POST /invoices/<id>/` | Fix screen: save, approve, reject |
| `GET /log/` | Registration log |

Details and acceptance criteria are in specs 008–010.
