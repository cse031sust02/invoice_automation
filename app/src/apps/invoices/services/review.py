"""A person corrects an invoice, answers what the checks asked, and approves or rejects it.

Approving never skips checks: all 8 run again on the confirmed values. Only the handwriting
check and a supplier conflict can be decided by a person, and both are recorded by name.
"""

import json
from datetime import date
from typing import Any

from django.db import transaction

from apps.invoices.models import Correction, Decision, Invoice, Status
from apps.invoices.services.checking import check_invoice
from apps.invoices.services.registration import RegistrationResult, register_invoices
from apps.invoices.services.status import set_status

EDITABLE = {Status.READY, Status.NEEDS_REVIEW}
REJECTABLE = EDITABLE | {Status.CANNOT_REGISTER}
HEADER_FIELDS = (
    "supplier_name",
    "registration_no",
    "invoice_number",
    "issue_date",
    "due_date",
    "subtotal",
    "tax_total",
    "total",
)
LINE_FIELDS = ("description", "quantity", "unit", "unit_price", "amount", "tax_code")


class NotEditable(ValueError):
    pass


def is_editable(invoice: Invoice) -> bool:
    return invoice.status in EDITABLE


def _text(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, date):
        return value.isoformat()
    if isinstance(value, dict | list):
        return json.dumps(value, ensure_ascii=False, sort_keys=True)
    return str(value)


def _jsonable(values: dict[str, Any]) -> dict[str, Any]:
    """Form values (dates, ints) → the shape stored in Invoice.data."""
    out = {
        key: _text(values[key]) or None if key in ("issue_date", "due_date") else values[key]
        for key in HEADER_FIELDS
    }
    out["lines"] = [{field: line.get(field) for field in LINE_FIELDS} for line in values["lines"]]
    out["tax_breakdown"] = {
        code: {"taxable_amount": row.get("taxable_amount"), "tax": row.get("tax")}
        for code, row in (values.get("tax_breakdown") or {}).items()
    }
    return out


def diff(old: dict[str, Any], new: dict[str, Any]) -> list[tuple[str, str, str]]:
    """(field, old, new) for every changed value."""
    changes = []
    for key in HEADER_FIELDS:
        if old.get(key) != new.get(key):
            changes.append((key, _text(old.get(key)), _text(new.get(key))))
    old_lines, new_lines = old.get("lines", []), new.get("lines", [])
    for i in range(max(len(old_lines), len(new_lines))):
        if i >= len(old_lines):
            changes.append((f"lines[{i}]", "", _text(new_lines[i])))
        elif i >= len(new_lines):
            changes.append((f"lines[{i}]", _text(old_lines[i]), ""))
        else:
            for field in LINE_FIELDS:
                if old_lines[i].get(field) != new_lines[i].get(field):
                    changes.append(
                        (
                            f"lines[{i}].{field}",
                            _text(old_lines[i].get(field)),
                            _text(new_lines[i].get(field)),
                        )
                    )
    old_tax, new_tax = old.get("tax_breakdown", {}), new.get("tax_breakdown", {})
    for code in sorted(set(old_tax) | set(new_tax)):
        for field in ("taxable_amount", "tax"):
            before = (old_tax.get(code) or {}).get(field)
            after = (new_tax.get(code) or {}).get(field)
            if before != after:
                changes.append((f"tax_breakdown.{code}.{field}", _text(before), _text(after)))
    return changes


def _reviews(invoice: Invoice, actor: str, handwriting_checked: bool, supplier_code: str) -> dict:
    reviews = dict(invoice.reviews or {})
    if handwriting_checked:
        if not reviews.get("handwriting_checked_by"):
            reviews["handwriting_checked_by"] = actor
    else:
        reviews.pop("handwriting_checked_by", None)
    if supplier_code:
        current = reviews.get("supplier_chosen") or {}
        if current.get("code") != supplier_code:
            reviews["supplier_chosen"] = {"code": supplier_code, "by": actor}
    else:
        reviews.pop("supplier_chosen", None)
    return reviews


def _decisions(invoice: Invoice, old: dict, new: dict, actor: str) -> list[Decision]:
    """What changed in the answers, as dated records."""
    made = []
    if new.get("handwriting_checked_by") and not old.get("handwriting_checked_by"):
        made.append(Decision.Kind.HANDWRITING_CONFIRMED)
    if old.get("handwriting_checked_by") and not new.get("handwriting_checked_by"):
        made.append(Decision.Kind.HANDWRITING_WITHDRAWN)
    out = [Decision(invoice=invoice, kind=kind, actor=actor) for kind in made]
    old_code = (old.get("supplier_chosen") or {}).get("code", "")
    new_code = (new.get("supplier_chosen") or {}).get("code", "")
    if new_code and new_code != old_code:
        out.append(
            Decision(
                invoice=invoice, kind=Decision.Kind.SUPPLIER_CHOSEN, value=new_code, actor=actor
            )
        )
    elif old_code and not new_code:
        out.append(
            Decision(
                invoice=invoice, kind=Decision.Kind.SUPPLIER_CLEARED, value=old_code, actor=actor
            )
        )
    return out


def save_corrections(
    invoice: Invoice,
    values: dict[str, Any],
    actor: str,
    handwriting_checked: bool = False,
    supplier_code: str = "",
) -> str:
    """Store the confirmed values and decisions, then run every check again.

    Raises AccountingUnavailableForChecks (and saves nothing) if the accounting system
    can't be reached for the checks.
    """
    invoice.refresh_from_db()
    if not is_editable(invoice):
        raise NotEditable(f"A {invoice.get_status_display()} invoice can't be changed here.")

    old = invoice.data or {}
    new = {
        **_jsonable(values),
        "handwritten_marks": old.get("handwritten_marks", []),
        "problems": [],  # the person entered valid values
    }
    with transaction.atomic():
        Correction.objects.bulk_create(
            Correction(invoice=invoice, field=f, old_value=o, new_value=n, actor=actor)
            for f, o, n in diff(old, new)
        )
        reviews = _reviews(invoice, actor, handwriting_checked, supplier_code)
        Decision.objects.bulk_create(_decisions(invoice, invoice.reviews or {}, reviews, actor))
        invoice.data = new
        invoice.invoice_number = new.get("invoice_number") or ""
        invoice.reviews = reviews
        invoice.save(update_fields=["data", "invoice_number", "reviews", "updated_at"])
        # Inside the transaction: if the checks can't run, nothing is saved.
        return check_invoice(invoice, actor=actor)


def approve(
    invoice: Invoice,
    values: dict[str, Any],
    actor: str,
    handwriting_checked: bool = False,
    supplier_code: str = "",
) -> RegistrationResult | None:
    """Save, check again, and register only if every check now passes."""
    status = save_corrections(invoice, values, actor, handwriting_checked, supplier_code)
    if status != Status.READY:
        return None
    (result,) = register_invoices([invoice], actor=actor)
    return result


def reject(invoice: Invoice, actor: str, reason: str) -> None:
    invoice.refresh_from_db()
    reason = (reason or "").strip()
    if not reason:
        raise ValueError("Give a reason for rejecting the invoice.")
    if invoice.status not in REJECTABLE:
        raise NotEditable(f"A {invoice.get_status_display()} invoice can't be rejected here.")
    set_status(invoice, Status.REJECTED, actor=actor, reason=f"Rejected by {actor}: {reason}")
