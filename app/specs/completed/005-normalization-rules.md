# SPEC-005 — Normalization Rules

## Status
Completed

## Goal
Turn the printed text the LLM returns into the exact values the accounting API accepts, with plain, tested Python, and report every value that can't be converted instead of guessing.

## User Story
As an accounting clerk,
I want dates, amounts and tax rates converted the same way every time
so that what is registered matches the paper, and anything unclear is shown to me instead of guessed.

## Requirements

### Location
`src/apps/invoices/rules/normalize.py`. Pure functions: no database, no network, no Django settings.

### Entry point
`normalize_invoice(raw: RawInvoice) -> NormalizedInvoice`. It never raises. A value it can't convert becomes `None` and adds a `Problem(field, raw_value, message)`. Problems feed check 1 ("required fields present") in SPEC-006 and are shown on the fix screen.

### Field rules

| Field | Printed | Result | Can't convert → problem |
|---|---|---|---|
| Amounts (`amount`, `subtotal`, `tax_total`, `total`, tax breakdown) | `¥1,560,988`, `￥72,000`, `30,000円`, `1,980` | `int` | Decimals, letters, empty |
| Negative amounts | `△30,000`, `△ 30,000`, `▲30,000`, `-30,000` | `-30000` | |
| `quantity`, `unit_price` | `120`, `1,250`, `null` | `int` or `None` | Decimals (`1.5`): the API takes integers only |
| Dates | `2026年1月7日`, `2026/01/18`, `2026/2/25`, `2026-01-18`, `2026.1.18` | `date` | Not a real date (`2026/2/30`) |
| Era dates | `令和8年2月5日`, `令和元年5月1日`, `平成31年4月30日` | `date` (令和 N = 2018 + N, 平成 N = 1988 + N) | Unknown era |
| Line tax rate | `10%`, `8%`, `10％`, `軽減8%` | `T10`, `T08` | Any other rate or mark (`※`, `5%`) |
| Line with no tax rate printed | `null` | The rate from the tax breakdown if it lists **exactly one** rate | Breakdown has several rates or none |
| `unit` | `個`, `null` | as printed, or `式` | |
| Registration number | `T1010001000101`, `T 1010-0010-00101`, `Ｔ１０１…` | `T` + 13 digits | Kept as `None`; supplier is then matched by name |
| Invoice number | `YM-2026-0107`, `ＹＭ－２０２６－０１０７` | Half-width, trimmed | |
| Supplier name | `ヤマダ製作所` | Trimmed, full-width/half-width unified (NFKC) | |

- All text is NFKC-normalized first, so full-width digits and symbols (`１２０`, `％`, `－`) are handled once.
- **Missing is not a problem here:** a value that isn't printed (`null` or blank) becomes `None` with no problem. Check 1 (required fields) in SPEC-006 decides whether it matters.
- **Not inferred:** a line with a missing amount stays `None`; a missing `tax_total` stays `None` (checks use the breakdown); `※` is not assumed to mean 8%.

### Output: `NormalizedInvoice`
`supplier_name`, `registration_no`, `invoice_number`, `issue_date`, `due_date`, `lines` (`description`, `quantity`, `unit`, `unit_price`, `amount`, `tax_code`), `subtotal`, `tax_total`, `total`, `tax_breakdown` (`{tax_code: (taxable_amount, tax)}`), `handwritten_marks` (unchanged), `problems`.

Line `description` is kept as printed (trimmed). Turning a `NormalizedInvoice` into an API payload is done in SPEC-007.

## API
None.

## Acceptance Criteria
- [x] Every row in the field rules table has a test for each printed example, including the "can't convert" column.
- [x] Unconvertible values become `None` with a `Problem` naming the field, the raw text and the reason; `normalize_invoice()` never raises.
- [x] A line without a printed rate takes the single breakdown rate; with two breakdown rates it gets a problem.
- [x] On the 12 recorded samples: no problems, every printed total equals the total in `docs/discovery/invoices.md`, and:
  - 01: every unit is `式`.
  - 11: issue date `2026-02-05`, due date `2026-03-31`.
  - 12: the discount line is `-30000`.
  - 03 and 08: lines are split between `T08` and `T10`.
- [x] The module imports nothing from Django or the network (checked by a test).

## Security
- None. Pure functions on data already in memory.

## Out of Scope
- Arithmetic, partner, duplicate and handwriting checks, and the status decision (SPEC-006).
- Building the API payload (SPEC-007).
- Editing values on the fix screen (SPEC-009).
