"""Build the accounting API's JSON body from checked invoice data. Pure."""

from typing import Any

from apps.invoices.rules.checks import calculated_tax
from apps.invoices.rules.normalize import NormalizedInvoice


def build_payload(invoice: NormalizedInvoice, partner_code: str) -> dict[str, Any]:
    """Totals are calculated the API's way; they equal the printed ones once checks pass."""
    subtotal = sum(line.amount for line in invoice.lines)
    tax = sum(calculated_tax(invoice).values())
    return {
        "partner_code": partner_code,
        "invoice_number": invoice.invoice_number,
        "issue_date": invoice.issue_date.isoformat(),
        "due_date": invoice.due_date.isoformat(),
        "currency": "JPY",
        "lines": [
            {
                "description": line.description,
                "quantity": line.quantity,
                "unit": line.unit,
                "unit_price": line.unit_price,
                "amount": line.amount,
                "tax_code": line.tax_code,
            }
            for line in invoice.lines
        ],
        "subtotal": subtotal,
        "tax_amount": tax,
        "total_amount": subtotal + tax,
    }
