from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal
from typing import Any


@dataclass(frozen=True)
class Partner:
    code: str
    name: str
    aliases: tuple[str, ...]
    registration_no: str

    @classmethod
    def from_api(cls, data: dict[str, Any]) -> "Partner":
        return cls(
            code=data["partner_code"],
            name=data["name"],
            aliases=tuple(data.get("aliases") or ()),
            registration_no=data.get("registration_no") or "",
        )


@dataclass(frozen=True)
class TaxCode:
    code: str
    rate: Decimal
    label: str

    @classmethod
    def from_api(cls, data: dict[str, Any]) -> "TaxCode":
        return cls(code=data["tax_code"], rate=Decimal(str(data["rate"])), label=data["label"])


@dataclass(frozen=True)
class InvoiceLine:
    description: str
    unit: str
    amount: int
    tax_code: str
    quantity: int | None = None
    unit_price: int | None = None

    def to_json(self) -> dict[str, Any]:
        return {
            "description": self.description,
            "quantity": self.quantity,
            "unit": self.unit,
            "unit_price": self.unit_price,
            "amount": self.amount,
            "tax_code": self.tax_code,
        }


@dataclass(frozen=True)
class InvoicePayload:
    partner_code: str
    invoice_number: str
    issue_date: date
    due_date: date
    subtotal: int
    tax_amount: int
    total_amount: int
    lines: tuple[InvoiceLine, ...] = field(default_factory=tuple)

    @classmethod
    def from_json(cls, data: dict[str, Any]) -> "InvoicePayload":
        return cls(
            partner_code=data["partner_code"],
            invoice_number=data["invoice_number"],
            issue_date=date.fromisoformat(data["issue_date"]),
            due_date=date.fromisoformat(data["due_date"]),
            subtotal=data["subtotal"],
            tax_amount=data["tax_amount"],
            total_amount=data["total_amount"],
            lines=tuple(
                InvoiceLine(
                    description=line["description"],
                    unit=line["unit"],
                    amount=line["amount"],
                    tax_code=line["tax_code"],
                    quantity=line.get("quantity"),
                    unit_price=line.get("unit_price"),
                )
                for line in data["lines"]
            ),
        )

    def to_json(self) -> dict[str, Any]:
        return {
            "partner_code": self.partner_code,
            "invoice_number": self.invoice_number,
            "issue_date": self.issue_date.isoformat(),
            "due_date": self.due_date.isoformat(),
            "currency": "JPY",
            "lines": [line.to_json() for line in self.lines],
            "subtotal": self.subtotal,
            "tax_amount": self.tax_amount,
            "total_amount": self.total_amount,
        }


@dataclass(frozen=True)
class RegisteredInvoice:
    accounting_id: str
    partner_code: str
    invoice_number: str
    issue_date: date
    due_date: date
    subtotal: int
    tax_amount: int
    total_amount: int
    line_count: int

    @classmethod
    def from_api(cls, data: dict[str, Any]) -> "RegisteredInvoice":
        return cls(
            accounting_id=data["accounting_id"],
            partner_code=data["partner_code"],
            invoice_number=data["invoice_number"],
            issue_date=date.fromisoformat(data["issue_date"]),
            due_date=date.fromisoformat(data["due_date"]),
            subtotal=data["subtotal"],
            tax_amount=data["tax_amount"],
            total_amount=data["total_amount"],
            line_count=data["line_count"],
        )
