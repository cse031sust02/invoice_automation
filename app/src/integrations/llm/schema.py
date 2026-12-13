"""What the model returns: printed text only, never converted values."""

import json
from dataclasses import asdict, dataclass, field
from typing import Any

FIELD_NAMES = (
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
)
NEAR_FIELD_CHOICES = (*FIELD_NAMES, "other")

LINE_FIELDS = ("description", "quantity", "unit", "unit_price", "amount", "tax_rate")
TAX_FIELDS = ("rate", "taxable_amount", "tax")
INVOICE_TEXT_FIELDS = (
    "supplier_name",
    "supplier_registration_no",
    "invoice_number",
    "issue_date",
    "due_date",
    "subtotal",
    "tax_total",
    "total",
)


@dataclass(frozen=True)
class RawLine:
    description: str | None = None
    quantity: str | None = None
    unit: str | None = None
    unit_price: str | None = None
    amount: str | None = None
    tax_rate: str | None = None


@dataclass(frozen=True)
class RawTaxBreakdown:
    rate: str | None = None
    taxable_amount: str | None = None
    tax: str | None = None


@dataclass(frozen=True)
class HandwrittenMark:
    text: str
    near_field: str
    description: str | None = None


@dataclass(frozen=True)
class RawInvoice:
    supplier_name: str | None = None
    supplier_registration_no: str | None = None
    invoice_number: str | None = None
    issue_date: str | None = None
    due_date: str | None = None
    subtotal: str | None = None
    tax_total: str | None = None
    total: str | None = None
    lines: tuple[RawLine, ...] = field(default_factory=tuple)
    tax_breakdown: tuple[RawTaxBreakdown, ...] = field(default_factory=tuple)
    handwritten_marks: tuple[HandwrittenMark, ...] = field(default_factory=tuple)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


# --- JSON schema sent to the model ---

_TEXT = {"type": ["string", "null"]}


def _object(fields: tuple[str, ...], extra: dict | None = None) -> dict:
    properties = {name: dict(_TEXT) for name in fields}
    properties.update(extra or {})
    return {
        "type": "object",
        "properties": properties,
        "required": list(properties),
        "additionalProperties": False,
    }


RESPONSE_SCHEMA: dict[str, Any] = _object(
    INVOICE_TEXT_FIELDS,
    {
        "lines": {"type": "array", "items": _object(LINE_FIELDS)},
        "tax_breakdown": {"type": "array", "items": _object(TAX_FIELDS)},
        "handwritten_marks": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "text": {"type": "string"},
                    "near_field": {"type": "string", "enum": list(NEAR_FIELD_CHOICES)},
                    "description": dict(_TEXT),
                },
                "required": ["text", "near_field", "description"],
                "additionalProperties": False,
            },
        },
    },
)


# --- Parsing ---


def parse_raw_invoice(answer: str | dict) -> RawInvoice:
    """Parse and strictly validate a model answer. Raises TranscriptionError."""
    from integrations.llm.base import TranscriptionError

    if isinstance(answer, str):
        try:
            answer = json.loads(answer)
        except ValueError as exc:
            raise TranscriptionError("answer is not valid JSON") from exc
    if not isinstance(answer, dict):
        raise TranscriptionError("answer is not a JSON object")

    def text(obj: dict, name: str, where: str) -> str | None:
        value = obj.get(name)
        if value is not None and not isinstance(value, str):
            raise TranscriptionError(f"{where}{name} must be text, got {type(value).__name__}")
        return value

    def items(name: str) -> list[dict]:
        value = answer.get(name, [])
        if not isinstance(value, list) or not all(isinstance(i, dict) for i in value):
            raise TranscriptionError(f"{name} must be a list of objects")
        return value

    if not isinstance(answer.get("lines"), list):
        raise TranscriptionError("lines must be a list")

    lines = tuple(
        RawLine(**{f: text(item, f, f"lines[{i}].") for f in LINE_FIELDS})
        for i, item in enumerate(items("lines"))
    )
    tax_breakdown = tuple(
        RawTaxBreakdown(**{f: text(item, f, f"tax_breakdown[{i}].") for f in TAX_FIELDS})
        for i, item in enumerate(items("tax_breakdown"))
    )
    marks = []
    for i, item in enumerate(items("handwritten_marks")):
        mark_text = text(item, "text", f"handwritten_marks[{i}].") or ""
        near = text(item, "near_field", f"handwritten_marks[{i}].")
        marks.append(
            HandwrittenMark(
                text=mark_text,
                near_field=near if near in NEAR_FIELD_CHOICES else "other",
                description=text(item, "description", f"handwritten_marks[{i}]."),
            )
        )

    return RawInvoice(
        **{f: text(answer, f, "") for f in INVOICE_TEXT_FIELDS},
        lines=lines,
        tax_breakdown=tax_breakdown,
        handwritten_marks=tuple(marks),
    )
