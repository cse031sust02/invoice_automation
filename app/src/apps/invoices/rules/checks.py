"""The 8 checks and the status decision. Pure functions.

An invoice is Ready only when every check passes. Nothing here uses the LLM's opinion.
"""

import re
from dataclasses import dataclass, field
from typing import Any

from apps.invoices.rules.normalize import NormalizedInvoice
from apps.invoices.rules.partners import PartnerRecord, match_partner

READY = "READY"
NEEDS_REVIEW = "NEEDS_REVIEW"
CANNOT_REGISTER = "CANNOT_REGISTER"

TAX_RATE_PERCENT = {"T10": 10, "T08": 8}

CORRECTION_SIGNS = re.compile(r"変更|訂正|修正|→|⇒|➡")
SENT_FIELDS = {
    "supplier_name",
    "supplier_registration_no",
    "invoice_number",
    "issue_date",
    "due_date",
    "lines",
    "subtotal",
    "tax_total",
    "total",
    "tax_breakdown",
}


@dataclass(frozen=True)
class KnownInvoice:
    """An invoice that already exists: in the accounting system, or earlier with us."""

    partner_code: str
    invoice_number: str
    where: str  # for the message, e.g. "the accounting system (ACC-0001)"
    invoice_id: int | None = None  # our earlier upload, if it is one
    accounting_id: str = ""  # its record in the accounting system, if registered


@dataclass(frozen=True)
class CheckOutcome:
    number: int
    name: str
    passed: bool
    outcome: str  # "" when passed, else NEEDS_REVIEW or CANNOT_REGISTER
    message: str
    details: dict[str, Any] = field(default_factory=dict)


def yen(amount: int) -> str:
    return f"¥{amount:,}"


def _pass(number, name, message, **details) -> CheckOutcome:
    return CheckOutcome(number, name, True, "", message, details)


def _fail(number, name, outcome, message, **details) -> CheckOutcome:
    return CheckOutcome(number, name, False, outcome, message, details)


def _skipped(number, name, why) -> CheckOutcome:
    return CheckOutcome(number, name, True, "", f"Not checked: {why}.", {"skipped": True})


def calculated_tax(invoice: NormalizedInvoice) -> dict[str, int]:
    """Tax per code, the accounting API's way: floor(subtotal for that code × rate)."""
    by_code: dict[str, int] = {}
    for line in invoice.lines:
        by_code[line.tax_code] = by_code.get(line.tax_code, 0) + line.amount
    return {code: amount * TAX_RATE_PERCENT[code] // 100 for code, amount in by_code.items()}


def lines_complete(invoice: NormalizedInvoice) -> bool:
    return bool(invoice.lines) and all(
        line.amount is not None and line.tax_code in TAX_RATE_PERCENT for line in invoice.lines
    )


# --- The checks ---


def check_required_fields(invoice: NormalizedInvoice) -> CheckOutcome:
    name = "Required fields"
    missing = []
    if not (invoice.supplier_name or invoice.registration_no):
        missing.append("supplier")
    for label, value in [
        ("invoice number", invoice.invoice_number),
        ("issue date", invoice.issue_date),
        ("due date", invoice.due_date),
        ("subtotal", invoice.subtotal),
        ("total", invoice.total),
    ]:
        if value is None:
            missing.append(label)
    if not invoice.lines:
        missing.append("line items")
    for i, line in enumerate(invoice.lines, start=1):
        for label, value in [
            ("description", line.description),
            ("amount", line.amount),
            ("tax rate", line.tax_code),
        ]:
            if value is None:
                missing.append(f"line {i} {label}")
    if invoice.tax_total is None and not invoice.tax_breakdown:
        missing.append("consumption tax")

    problems = [p.message for p in invoice.problems]
    if missing or problems:
        parts = []
        if missing:
            parts.append("Missing: " + ", ".join(missing) + ".")
        if problems:
            parts.append("Could not read: " + "; ".join(problems) + ".")
        return _fail(1, name, NEEDS_REVIEW, " ".join(parts), missing=missing, problems=problems)
    return _pass(1, name, "All required fields are present.")


def check_dates(invoice: NormalizedInvoice) -> CheckOutcome:
    name = "Dates"
    if invoice.issue_date is None or invoice.due_date is None:
        return _skipped(2, name, "a date is missing")
    if invoice.due_date < invoice.issue_date:
        return _fail(
            2,
            name,
            NEEDS_REVIEW,
            f"Due date {invoice.due_date} is before issue date {invoice.issue_date}.",
        )
    return _pass(2, name, "Due date is on or after the issue date.")


def check_lines_match_subtotal(invoice: NormalizedInvoice) -> CheckOutcome:
    name = "Lines add up to subtotal"
    if invoice.subtotal is None or not lines_complete(invoice):
        return _skipped(3, name, "lines or subtotal are incomplete")
    lines_sum = sum(line.amount for line in invoice.lines)
    if lines_sum != invoice.subtotal:
        diff = invoice.subtotal - lines_sum
        return _fail(
            3,
            name,
            NEEDS_REVIEW,
            f"Printed subtotal {yen(invoice.subtotal)} is {yen(abs(diff))} "
            f"{'more' if diff > 0 else 'less'} than the lines add up to ({yen(lines_sum)}).",
            lines_sum=lines_sum,
            printed=invoice.subtotal,
        )
    return _pass(3, name, f"Lines add up to the subtotal ({yen(lines_sum)}).")


def check_tax(invoice: NormalizedInvoice) -> CheckOutcome:
    name = "Consumption tax"
    if not lines_complete(invoice):
        return _skipped(4, name, "lines are incomplete")
    expected = calculated_tax(invoice)
    taxable: dict[str, int] = {}
    for line in invoice.lines:
        taxable[line.tax_code] = taxable.get(line.tax_code, 0) + line.amount

    errors = []
    for code in sorted(set(expected) | set(invoice.tax_breakdown)):
        printed = invoice.tax_breakdown.get(code)
        if printed is None:
            continue
        rate = TAX_RATE_PERCENT[code]
        if printed.taxable_amount is not None and printed.taxable_amount != taxable.get(code, 0):
            errors.append(
                f"{rate}% taxable amount is printed as {yen(printed.taxable_amount)} "
                f"but the {rate}% lines add up to {yen(taxable.get(code, 0))}"
            )
        if printed.tax is not None and printed.tax != expected.get(code, 0):
            errors.append(
                f"{rate}% tax is printed as {yen(printed.tax)} "
                f"but calculates to {yen(expected.get(code, 0))}"
            )
    total_tax = sum(expected.values())
    if invoice.tax_total is not None and invoice.tax_total != total_tax:
        errors.append(
            f"tax is printed as {yen(invoice.tax_total)} but calculates to {yen(total_tax)}"
        )

    details = {"calculated": expected, "calculated_total": total_tax}
    if errors:
        message = "; ".join(errors)
        return _fail(4, name, NEEDS_REVIEW, message[0].upper() + message[1:] + ".", **details)
    return _pass(4, name, f"Tax matches ({yen(total_tax)}).", **details)


def check_total(invoice: NormalizedInvoice) -> CheckOutcome:
    name = "Total"
    if invoice.total is None or not lines_complete(invoice):
        return _skipped(5, name, "lines or total are incomplete")
    lines_sum = sum(line.amount for line in invoice.lines)
    expected = lines_sum + sum(calculated_tax(invoice).values())
    if invoice.total != expected:
        diff = invoice.total - expected
        return _fail(
            5,
            name,
            NEEDS_REVIEW,
            f"Printed total {yen(invoice.total)} is {yen(abs(diff))} "
            f"{'more' if diff > 0 else 'less'} than subtotal + tax ({yen(expected)}).",
            calculated=expected,
            printed=invoice.total,
        )
    return _pass(5, name, f"Total matches subtotal + tax ({yen(expected)}).")


def check_handwriting(invoice: NormalizedInvoice, checked_by: str | None = None) -> CheckOutcome:
    name = "Handwriting"
    flagged, notes = [], []
    for mark in invoice.handwritten_marks:
        is_correction = bool(CORRECTION_SIGNS.search(mark.text or ""))
        if is_correction or mark.near_field in SENT_FIELDS:
            flagged.append(mark)
        else:
            notes.append(mark)
    note_texts = [m.text for m in notes]
    if flagged and checked_by:
        return _pass(
            6,
            name,
            f"Handwritten change checked against the original by {checked_by}.",
            flagged=[m.text for m in flagged],
            notes=note_texts,
            checked_by=checked_by,
        )
    if flagged:
        marks = ", ".join(f"'{m.text}'" for m in flagged)
        return _fail(
            6,
            name,
            NEEDS_REVIEW,
            f"Handwritten change on the invoice ({marks}). "
            "Check the original and confirm which value is correct.",
            flagged=[m.text for m in flagged],
            notes=note_texts,
        )
    if notes:
        return _pass(
            6, name, f"Handwritten notes only ({', '.join(note_texts)}).", notes=note_texts
        )
    return _pass(6, name, "No handwriting.")


def check_supplier(
    invoice: NormalizedInvoice,
    partners: list[PartnerRecord],
    chosen: dict[str, str] | None = None,
) -> CheckOutcome:
    name = "Supplier"
    picked = next((p for p in partners if chosen and p.code == chosen.get("code")), None)
    if picked:
        return _pass(
            7,
            name,
            f"Chosen by {chosen.get('by')}: {picked.name} ({picked.code}).",
            partner_code=picked.code,
            method="chosen",
            chosen_by=chosen.get("by"),
        )
    match = match_partner(invoice.supplier_name, invoice.registration_no, partners)
    printed = invoice.supplier_name or invoice.registration_no or "(no supplier)"
    if match.conflict:
        return _fail(
            7,
            name,
            NEEDS_REVIEW,
            match.conflict + ". Choose the right supplier.",
            partner_code=match.partner.code if match.partner else None,
        )
    if match.partner is None:
        reg = f" (registration number {invoice.registration_no})" if invoice.registration_no else ""
        return _fail(
            7,
            name,
            CANNOT_REGISTER,
            f"Supplier '{printed}'{reg} is not in the accounting system's partner list.",
            printed_name=invoice.supplier_name,
            registration_no=invoice.registration_no,
        )
    how = {
        "chosen": "by a person",
        "registration_no": "by registration number",
        "name": "by name",
        "name_without_legal_form": "by name",
    }[match.method]
    return _pass(
        7,
        name,
        f"Matched {how} to {match.partner.name} ({match.partner.code}).",
        partner_code=match.partner.code,
        method=match.method,
    )


def check_duplicate(
    invoice: NormalizedInvoice, partner_code: str | None, known: list[KnownInvoice]
) -> CheckOutcome:
    name = "Duplicate"
    if not partner_code or not invoice.invoice_number:
        return _skipped(8, name, "supplier or invoice number is unknown")
    same = next(
        (
            k
            for k in known
            if k.partner_code == partner_code and k.invoice_number == invoice.invoice_number
        ),
        None,
    )
    if same:
        return _fail(
            8,
            name,
            CANNOT_REGISTER,
            f"Invoice {invoice.invoice_number} from this supplier is already in {same.where}.",
            duplicate_of=same.where,
            duplicate_invoice_id=same.invoice_id,
            duplicate_accounting_id=same.accounting_id,
        )
    return _pass(8, name, "Not registered before.")


# --- Run all and decide ---


def run_checks(
    invoice: NormalizedInvoice,
    partners: list[PartnerRecord],
    known: list[KnownInvoice],
    reviews: dict | None = None,
) -> list[CheckOutcome]:
    """`reviews`: decisions a person made, e.g. {"handwriting_checked_by": "demo",
    "supplier_chosen": {"code": "P-1003", "by": "demo"}}. Arithmetic is never reviewed away."""
    reviews = reviews or {}
    supplier = check_supplier(invoice, partners, reviews.get("supplier_chosen"))
    return [
        check_required_fields(invoice),
        check_dates(invoice),
        check_lines_match_subtotal(invoice),
        check_tax(invoice),
        check_total(invoice),
        check_handwriting(invoice, reviews.get("handwriting_checked_by")),
        supplier,
        check_duplicate(
            invoice, supplier.details.get("partner_code") if supplier.passed else None, known
        ),
    ]


def decide_status(outcomes: list[CheckOutcome]) -> tuple[str, str]:
    """Can't register wins over Needs review. No failures → Ready."""
    failed = [o for o in outcomes if not o.passed]
    blocking = [o for o in failed if o.outcome == CANNOT_REGISTER]
    if blocking:
        return CANNOT_REGISTER, blocking[0].message
    if failed:
        return NEEDS_REVIEW, failed[0].message
    return READY, "All checks passed."
