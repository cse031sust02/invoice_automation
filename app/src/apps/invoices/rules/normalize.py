"""Turn printed invoice text into the values the accounting API accepts.

Pure functions: no Django, no database, no network. Nothing is guessed: a value that
can't be converted becomes None and is reported as a Problem.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field
from datetime import date
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from integrations.llm.schema import RawInvoice

DEFAULT_UNIT = "式"
TAX_CODES = {10: "T10", 8: "T08"}
ERAS = {"令和": 2018, "平成": 1988}

NEGATIVE_MARKS = ("△", "▲", "-", "−")
_AMOUNT_NOISE = re.compile(r"[¥,\s円]")
_DIGITS = re.compile(r"\d+")
_ERA_DATE = re.compile(
    r"^(?P<era>令和|平成)(?P<year>元|\d{1,2})年(?P<month>\d{1,2})月(?P<day>\d{1,2})日?$"
)
_WESTERN_DATE = re.compile(
    r"^(?P<year>\d{4})[年/.\-](?P<month>\d{1,2})[月/.\-](?P<day>\d{1,2})日?$"
)
_RATE = re.compile(r"(\d+(?:\.\d+)?)%")
_REGISTRATION_NO = re.compile(r"^T\d{13}$")


class NormalizeError(ValueError):
    """A printed value that can't be converted. The message says why."""


@dataclass(frozen=True)
class Problem:
    field: str
    raw_value: str | None
    message: str


@dataclass(frozen=True)
class HandwrittenNote:
    text: str
    near_field: str
    description: str | None = None


@dataclass(frozen=True)
class NormalizedLine:
    description: str | None
    quantity: int | None
    unit: str
    unit_price: int | None
    amount: int | None
    tax_code: str | None


@dataclass(frozen=True)
class TaxBreakdown:
    taxable_amount: int | None
    tax: int | None


@dataclass(frozen=True)
class NormalizedInvoice:
    supplier_name: str | None
    registration_no: str | None
    invoice_number: str | None
    issue_date: date | None
    due_date: date | None
    subtotal: int | None
    tax_total: int | None
    total: int | None
    lines: tuple[NormalizedLine, ...]
    tax_breakdown: dict[str, TaxBreakdown]
    handwritten_marks: tuple[HandwrittenNote, ...]
    problems: tuple[Problem, ...] = field(default_factory=tuple)


# --- Single values. Each returns None for "not printed" and raises NormalizeError. ---


def clean_text(text: str | None) -> str | None:
    """NFKC (full-width → half-width digits and symbols) and trim. Blank → None."""
    if text is None:
        return None
    text = unicodedata.normalize("NFKC", text).strip()
    return text or None


def parse_amount(text: str | None) -> int | None:
    """'¥1,560,988' → 1560988, '△ 30,000' → -30000. Integers only."""
    text = clean_text(text)
    if text is None:
        return None
    negative = text.startswith(NEGATIVE_MARKS)
    if negative:
        text = text[1:]
    digits = _AMOUNT_NOISE.sub("", text)
    if not digits:
        return None
    if "." in digits:
        raise NormalizeError("has decimals; the accounting system takes whole numbers only")
    if not digits.isdigit():
        raise NormalizeError("is not a number")
    value = int(digits)
    return -value if negative else value


def parse_date(text: str | None) -> date | None:
    """'2026年1月7日', '2026/2/25', '令和8年2月5日' → date."""
    text = clean_text(text)
    if text is None:
        return None
    text = re.sub(r"\s", "", text)

    if match := _ERA_DATE.match(text):
        era_year = 1 if match["year"] == "元" else int(match["year"])
        year = ERAS[match["era"]] + era_year
    elif match := _WESTERN_DATE.match(text):
        year = int(match["year"])
    else:
        raise NormalizeError("is not a date format we know")

    try:
        return date(year, int(match["month"]), int(match["day"]))
    except ValueError as exc:
        raise NormalizeError("is not a real date") from exc


def parse_tax_code(text: str | None) -> str | None:
    """'10%' → 'T10', '軽減8%' → 'T08'. Marks such as '※' are not interpreted."""
    text = clean_text(text)
    if text is None:
        return None
    match = _RATE.search(re.sub(r"\s", "", text))
    if not match:
        raise NormalizeError("is not a tax rate")
    rate = float(match[1])
    code = TAX_CODES.get(int(rate)) if rate.is_integer() else None
    if code is None:
        raise NormalizeError(f"rate {match[1]}% has no tax code (only 10% and 8%)")
    return code


def parse_registration_no(text: str | None) -> str | None:
    """'T 1010-0010-00101' → 'T1010001000101'. Anything else → None (match by name)."""
    text = clean_text(text)
    if text is None:
        return None
    compact = re.sub(r"[\s\-]", "", text).upper()
    return compact if _REGISTRATION_NO.match(compact) else None


def parse_unit(text: str | None) -> str:
    return clean_text(text) or DEFAULT_UNIT


# --- Whole invoice ---


class _Collector:
    """Runs a parser and records a Problem instead of raising."""

    def __init__(self):
        self.problems: list[Problem] = []

    def __call__(self, parser, raw: str | None, field_name: str):
        try:
            return parser(raw)
        except NormalizeError as exc:
            self.problems.append(Problem(field_name, raw, f"'{raw}' {exc}"))
            return None


def normalize_invoice(raw: RawInvoice) -> NormalizedInvoice:
    convert = _Collector()

    breakdown: dict[str, TaxBreakdown] = {}
    for i, row in enumerate(raw.tax_breakdown):
        code = convert(parse_tax_code, row.rate, f"tax_breakdown[{i}].rate")
        if code is None:
            continue
        breakdown[code] = TaxBreakdown(
            taxable_amount=convert(
                parse_amount, row.taxable_amount, f"tax_breakdown[{i}].taxable_amount"
            ),
            tax=convert(parse_amount, row.tax, f"tax_breakdown[{i}].tax"),
        )

    lines = []
    for i, line in enumerate(raw.lines):
        prefix = f"lines[{i}]"
        tax_code = convert(parse_tax_code, line.tax_rate, f"{prefix}.tax_rate")
        if tax_code is None and clean_text(line.tax_rate) is None:
            if len(breakdown) == 1:
                tax_code = next(iter(breakdown))
            else:
                convert.problems.append(
                    Problem(
                        f"{prefix}.tax_rate",
                        None,
                        f"no tax rate printed, and the tax breakdown lists {len(breakdown)} "
                        "rates, so the rate can't be chosen",
                    )
                )
        lines.append(
            NormalizedLine(
                description=(line.description or "").strip() or None,
                quantity=convert(parse_amount, line.quantity, f"{prefix}.quantity"),
                unit=parse_unit(line.unit),
                unit_price=convert(parse_amount, line.unit_price, f"{prefix}.unit_price"),
                amount=convert(parse_amount, line.amount, f"{prefix}.amount"),
                tax_code=tax_code,
            )
        )

    return NormalizedInvoice(
        supplier_name=clean_text(raw.supplier_name),
        registration_no=parse_registration_no(raw.supplier_registration_no),
        invoice_number=clean_text(raw.invoice_number),
        issue_date=convert(parse_date, raw.issue_date, "issue_date"),
        due_date=convert(parse_date, raw.due_date, "due_date"),
        subtotal=convert(parse_amount, raw.subtotal, "subtotal"),
        tax_total=convert(parse_amount, raw.tax_total, "tax_total"),
        total=convert(parse_amount, raw.total, "total"),
        lines=tuple(lines),
        tax_breakdown=breakdown,
        handwritten_marks=tuple(
            HandwrittenNote(m.text, m.near_field, m.description) for m in raw.handwritten_marks
        ),
        problems=tuple(convert.problems),
    )


# --- Storage: NormalizedInvoice <-> JSON-safe dict ---


def invoice_to_data(invoice: NormalizedInvoice) -> dict[str, Any]:
    def iso(value: date | None) -> str | None:
        return value.isoformat() if value else None

    return {
        "supplier_name": invoice.supplier_name,
        "registration_no": invoice.registration_no,
        "invoice_number": invoice.invoice_number,
        "issue_date": iso(invoice.issue_date),
        "due_date": iso(invoice.due_date),
        "subtotal": invoice.subtotal,
        "tax_total": invoice.tax_total,
        "total": invoice.total,
        "lines": [line.__dict__ for line in invoice.lines],
        "tax_breakdown": {code: row.__dict__ for code, row in invoice.tax_breakdown.items()},
        "handwritten_marks": [mark.__dict__ for mark in invoice.handwritten_marks],
        "problems": [problem.__dict__ for problem in invoice.problems],
    }


def invoice_from_data(data: dict[str, Any]) -> NormalizedInvoice:
    def from_iso(value: str | None) -> date | None:
        return date.fromisoformat(value) if value else None

    return NormalizedInvoice(
        supplier_name=data.get("supplier_name"),
        registration_no=data.get("registration_no"),
        invoice_number=data.get("invoice_number"),
        issue_date=from_iso(data.get("issue_date")),
        due_date=from_iso(data.get("due_date")),
        subtotal=data.get("subtotal"),
        tax_total=data.get("tax_total"),
        total=data.get("total"),
        lines=tuple(NormalizedLine(**line) for line in data.get("lines", [])),
        tax_breakdown={
            code: TaxBreakdown(**row) for code, row in data.get("tax_breakdown", {}).items()
        },
        handwritten_marks=tuple(HandwrittenNote(**m) for m in data.get("handwritten_marks", [])),
        problems=tuple(Problem(**p) for p in data.get("problems", [])),
    )
