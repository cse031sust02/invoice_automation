import re
from dataclasses import dataclass, field
from datetime import datetime, timedelta

from django.db import connection
from django.db.models import Count, Prefetch, QuerySet
from django.utils import timezone

from apps.invoices.models import Invoice, Outcome, Status, StatusChange
from apps.invoices.rules.checks import lines_complete
from apps.invoices.rules.normalize import invoice_from_data


def database_is_up() -> bool:
    try:
        with connection.cursor() as cursor:
            cursor.execute("SELECT 1")
            return cursor.fetchone() == (1,)
    except Exception:
        return False


def invoices_waiting_to_be_read() -> QuerySet[Invoice]:
    return Invoice.objects.filter(status=Status.UPLOADED).order_by("id")


def ready_invoices(batch_id: int | None = None) -> QuerySet[Invoice]:
    invoices = Invoice.objects.filter(status=Status.READY).order_by("id")
    return invoices.filter(batch_id=batch_id) if batch_id else invoices


def registration_log() -> QuerySet[Invoice]:
    """Every invoice that left the reading queue, newest change first."""
    return (
        Invoice.objects.exclude(status__in=[Status.UPLOADED, Status.READING])
        .prefetch_related("history", "attempts")
        .order_by("-updated_at", "-id")
    )


# --- Screens ---


@dataclass(frozen=True)
class InvoiceRow:
    """One invoice as the screens show it."""

    invoice: Invoice
    invoice_number: str
    supplier: str
    amount: int | None
    reason: str

    @property
    def id(self) -> int:
        return self.invoice.pk

    @property
    def status(self) -> str:
        return self.invoice.status


def _latest_reason(invoice: Invoice) -> str:
    history = getattr(invoice, "latest_history", None)
    if history is None:
        history = list(invoice.history.order_by("-id")[:1])
    return history[0].reason if history else ""


def to_row(invoice: Invoice) -> InvoiceRow:
    data = invoice.data or {}
    return InvoiceRow(
        invoice=invoice,
        invoice_number=data.get("invoice_number") or invoice.invoice_number or "",
        supplier=data.get("supplier_name") or "",
        amount=data.get("total"),
        reason=_latest_reason(invoice),
    )


def _with_latest_history(invoices: QuerySet[Invoice]) -> QuerySet[Invoice]:
    return invoices.prefetch_related(
        Prefetch(
            "history",
            queryset=StatusChange.objects.order_by("-id"),
            to_attr="latest_history",
        )
    )


def status_counts() -> dict[str, int]:
    rows = Invoice.objects.values("status").annotate(n=Count("id"))
    counts = {status: 0 for status in Status.values}
    counts.update({row["status"]: row["n"] for row in rows})
    return counts


def invoice_rows(status: str | None = None) -> list[InvoiceRow]:
    invoices = Invoice.objects.order_by("-id")
    if status in Status.values:
        invoices = invoices.filter(status=status)
    return [to_row(i) for i in _with_latest_history(invoices)]


def batch_rows(batch_id: int) -> list[InvoiceRow]:
    invoices = Invoice.objects.filter(batch_id=batch_id).order_by("id")
    return [to_row(i) for i in _with_latest_history(invoices)]


def invoice_detail(pk: int) -> Invoice:
    return Invoice.objects.prefetch_related("checks", "history", "attempts", "extractions").get(
        pk=pk
    )


WAITING_TO_START_AFTER = timedelta(seconds=15)


def _reading_started(row: InvoiceRow) -> datetime | None:
    """When the latest READING began, from the newest-first history."""
    history = getattr(row.invoice, "latest_history", [])
    return next((h.created_at for h in history if h.to_status == Status.READING), None)


def _reading_seconds(row: InvoiceRow) -> float | None:
    """How long a finished invoice took from READING to its result."""
    history = getattr(row.invoice, "latest_history", [])
    for newer, older in zip(history, history[1:], strict=False):
        if older.to_status == Status.READING and newer.from_status == Status.READING:
            return (newer.created_at - older.created_at).total_seconds()
    return None


def queue_positions() -> dict[int, int]:
    """Reading order of every waiting invoice: the worker takes the oldest first."""
    waiting = Invoice.objects.filter(status=Status.UPLOADED).order_by("id")
    return {pk: n for n, pk in enumerate(waiting.values_list("pk", flat=True), start=1)}


def batch_progress(batch_id: int, now: datetime | None = None) -> dict:
    now = now or timezone.now()
    rows = batch_rows(batch_id)
    statuses = [r.status for r in rows]
    busy = {Status.UPLOADED, Status.READING}
    counts = {
        "ready": statuses.count(Status.READY),
        "needs_review": statuses.count(Status.NEEDS_REVIEW),
        "cannot_register": statuses.count(Status.CANNOT_REGISTER),
        "read_failed": statuses.count(Status.READ_FAILED),
        "registered": statuses.count(Status.REGISTERED),
    }
    positions = queue_positions()

    current = None
    reading = next((r for r in rows if r.status == Status.READING), None)
    if reading:
        started = _reading_started(reading) or now
        current = {
            "id": reading.id,
            "filename": reading.invoice.original_filename,
            "stage": "checking" if reading.invoice.data else "reading",
            "seconds": max(0, int((now - started).total_seconds())),
        }

    durations = [d for r in rows if r.status not in busy and (d := _reading_seconds(r)) is not None]
    avg = sum(durations) / len(durations) if durations else None
    left = sum(1 for s in statuses if s in busy)
    eta = None
    if avg is not None and left:
        eta = max(0, round(avg * left - (current["seconds"] if current else 0)))

    from apps.invoices.services.pause import active_pause

    pause = active_pause(now) if Status.UPLOADED in statuses else None
    waiting_to_start = False
    if (
        pause is None
        and Status.UPLOADED in statuses
        and not Invoice.objects.filter(status=Status.READING).exists()
    ):
        last_change = (
            StatusChange.objects.order_by("-created_at")
            .values_list("created_at", flat=True)
            .first()
        )
        batch_created = Invoice.objects.filter(batch_id=batch_id).order_by("created_at").first()
        latest = max(t for t in (last_change, batch_created and batch_created.created_at) if t)
        waiting_to_start = now - latest > WAITING_TO_START_AFTER

    return {
        "id": batch_id,
        "total": len(rows),
        "done": sum(1 for s in statuses if s not in busy),
        "counts": counts,
        "current": current,
        "avg_seconds": round(avg) if avg is not None else None,
        "eta_seconds": eta,
        "waiting_to_start": waiting_to_start,
        "paused_until": pause.paused_until if pause else None,
        "pause_reason": pause.reason if pause else "",
        "invoices": rows,
        "positions": positions,
    }


# --- Fix screen (SPEC-009) ---

FIX_HOW = {
    1: "Fill in the highlighted fields from the original invoice.",
    2: "Compare the dates with the original and correct the wrong one.",
    3: "Correct the line amount that was misread. If the printed subtotal itself is wrong, "
    "use the calculated value, or reject the invoice.",
    4: "Correct the tax rate or amounts that were misread. If the printed tax itself is wrong, "
    "use the calculated value, or reject the invoice.",
    5: "If the printed total is a mistake on the paper, use the calculated total. "
    "Otherwise correct the misread amounts, or reject the invoice.",
    6: "Look at the note on the original. Correct the field it changes, then tick the box.",
    7: "Pick the partner this invoice really comes from.",
    8: "If the AI misread the invoice number or the supplier, correct it. "
    "If it really is the same invoice, reject it.",
    9: "Correct the values the accounting system objected to, then save and approve again.",
    10: "If the AI misread the supplier’s name or registration number, correct it. "
    "Otherwise the supplier has to be added to the accounting system first.",
}
CARD_TITLES = {
    1: "Some details are missing or unreadable",
    2: "Check the dates",
    3: "The lines don’t add up to the subtotal",
    4: "The consumption tax doesn’t match",
    5: "The total doesn’t match",
    6: "Please confirm the handwritten change",
    7: "Choose the supplier",
    8: "This may be a duplicate",
    9: "The accounting system refused it",
    10: "Supplier not found",
}
MISSING_FIELDS = {
    "supplier": "supplier_name",
    "invoice number": "invoice_number",
    "issue date": "issue_date",
    "due date": "due_date",
    "subtotal": "subtotal",
    "total": "total",
    "consumption tax": "tax_total",
}
LINE_LABELS = {"description": "description", "amount": "amount", "tax rate": "tax_code"}
HEADER_INPUTS = {
    "supplier_name",
    "registration_no",
    "invoice_number",
    "issue_date",
    "due_date",
    "subtotal",
    "tax_total",
    "total",
}
MISSING_LINE = re.compile(r"^line (\d+) (description|amount|tax rate)$")
READ_PATH = re.compile(r"^lines\[(\d+)\]\.(\w+)$")


def form_field(path: str | None) -> str | None:
    """A field path from reading or checking → the input name on the fix screen."""
    if not path:
        return None
    if path in MISSING_FIELDS:
        return MISSING_FIELDS[path]
    if match := MISSING_LINE.match(path):
        return f"lines-{int(match[1]) - 1}-{LINE_LABELS[match[2]]}"
    if match := READ_PATH.match(path):
        name = "tax_code" if match[2] == "tax_rate" else match[2]
        return f"lines-{match[1]}-{name}"
    if path == "supplier_registration_no":
        return "registration_no"
    if path.startswith("tax_breakdown"):
        return "tax_total"
    return path if path in HEADER_INPUTS else None


def _taxable_by_code(data: dict) -> dict[str, int]:
    invoice = invoice_from_data(data)
    if not lines_complete(invoice):
        return {}
    taxable: dict[str, int] = {}
    for line in invoice.lines:
        taxable[line.tax_code] = taxable.get(line.tax_code, 0) + line.amount
    return taxable


@dataclass
class FixCard:
    number: int
    title: str
    message: str
    answered: bool = False
    fields: list[str] = field(default_factory=list)
    fill: dict[str, int] = field(default_factory=dict)
    fill_label: str = ""
    marks: list[dict] = field(default_factory=list)
    choose_supplier: bool = False
    how: str = ""
    # (label, on the invoice, calculated) for arithmetic problems
    compare: list[tuple[str, int | None, int]] = field(default_factory=list)

    @property
    def difference(self) -> int | None:
        if len(self.compare) == 1 and self.compare[0][1] is not None:
            return self.compare[0][1] - self.compare[0][2]
        return None


def fix_cards(invoice: Invoice) -> list[FixCard]:
    """One card per thing the clerk has to look at, with the action that resolves it.

    Also returns the answered questions (handwriting reviewed, supplier chosen), so the
    clerk can see and undo them. Display only: the checks decide.
    """
    data = invoice.data or {}
    cards = []
    for check in invoice.checks.all():
        d = check.details or {}
        if check.number == 6 and (not check.passed or d.get("checked_by")):
            flagged = set(d.get("flagged", []))
            marks = [m for m in data.get("handwritten_marks", []) if m.get("text") in flagged]
            cards.append(
                FixCard(
                    6,
                    CARD_TITLES[6],
                    check.message,
                    answered=check.passed,
                    fields=[f for f in (form_field(m.get("near_field")) for m in marks) if f],
                    marks=marks,
                )
            )
        elif check.number == 7 and (
            (not check.passed and check.outcome == Outcome.NEEDS_REVIEW)
            or d.get("method") == "chosen"
        ):
            cards.append(
                FixCard(
                    7,
                    CARD_TITLES[7],
                    check.message,
                    answered=check.passed,
                    fields=["supplier_name", "registration_no"],
                    choose_supplier=True,
                )
            )
        elif check.passed or d.get("skipped"):
            continue
        elif check.number == 1:
            paths = d.get("missing", []) + [
                p["field"] for p in data.get("problems", []) if p.get("field")
            ]
            fields = [f for f in map(form_field, paths) if f]
            cards.append(FixCard(1, CARD_TITLES[1], check.message, fields=fields))
        elif check.number == 2:
            cards.append(
                FixCard(2, CARD_TITLES[2], check.message, fields=["issue_date", "due_date"])
            )
        elif check.number == 3:
            cards.append(
                FixCard(
                    3,
                    CARD_TITLES[3],
                    check.message,
                    fields=["subtotal"],
                    fill={"subtotal": d["lines_sum"]},
                    compare=[("Subtotal", d.get("printed"), d["lines_sum"])],
                    fill_label=f"Use calculated subtotal {_yen(d['lines_sum'])}",
                )
            )
        elif check.number == 4:
            fill = {"tax_total": d["calculated_total"]}
            for code, taxable in _taxable_by_code(data).items():
                fill[f"{code.lower()}_taxable"] = taxable
                fill[f"{code.lower()}_tax"] = d["calculated"].get(code, 0)
            cards.append(
                FixCard(
                    4,
                    CARD_TITLES[4],
                    check.message,
                    fields=["tax_total", "t10_tax", "t08_tax"],
                    fill=fill,
                    fill_label=f"Use calculated tax {_yen(d['calculated_total'])}",
                    compare=[("Tax", _printed_tax(data), d["calculated_total"])],
                )
            )
        elif check.number == 5:
            cards.append(
                FixCard(
                    5,
                    CARD_TITLES[5],
                    check.message,
                    fields=["total"],
                    fill={"total": d["calculated"]},
                    compare=[("Total", d.get("printed"), d["calculated"])],
                    fill_label=f"Use calculated total {_yen(d['calculated'])}",
                )
            )
        elif check.number == 7:  # not in the partner list
            cards.append(
                FixCard(
                    7,
                    CARD_TITLES[10],
                    check.message,
                    fields=["supplier_name", "registration_no"],
                    how=FIX_HOW[10],
                )
            )
        elif check.number == 8:
            cards.append(
                FixCard(
                    8,
                    CARD_TITLES[8],
                    check.message,
                    fields=["invoice_number", "supplier_name", "registration_no"],
                )
            )
        else:
            cards.append(FixCard(check.number, CARD_TITLES.get(check.number, ""), check.message))
    refusal = last_refusal(invoice)
    if refusal and invoice.status == Status.NEEDS_REVIEW and not cards:
        detail = f"{refusal.error_code}: {refusal.error_message}".strip(": ")
        cards.append(FixCard(9, CARD_TITLES[9], detail))
    for card in cards:
        card.how = card.how or FIX_HOW.get(card.number, "")
    return cards


def _printed_tax(data: dict) -> int | None:
    if data.get("tax_total") is not None:
        return data["tax_total"]
    taxes = [row.get("tax") for row in (data.get("tax_breakdown") or {}).values()]
    return sum(taxes) if taxes and None not in taxes else None


def _yen(amount: int) -> str:
    return f"¥{amount:,}"


def next_to_review(after: Invoice, status: str = Status.NEEDS_REVIEW) -> Invoice | None:
    """The next invoice that needs a person, oldest first; wraps around to earlier ones."""
    waiting = Invoice.objects.filter(status=status).exclude(pk=after.pk)
    return waiting.filter(pk__gt=after.pk).order_by("id").first() or waiting.order_by("id").first()


# --- Can't register screen (SPEC-010) ---


@dataclass
class Side:
    """One side of a duplicate comparison."""

    label: str
    supplier: str
    invoice_number: str
    issue_date: str
    total: int | None
    file: str = ""
    invoice_id: int | None = None
    accounting_id: str = ""


def _side(label: str, invoice: Invoice) -> Side:
    data = invoice.data or {}
    return Side(
        label,
        data.get("supplier_name") or "",
        data.get("invoice_number") or "",
        data.get("issue_date") or "",
        data.get("total"),
        invoice.original_filename,
        invoice.pk,
        invoice.accounting_id,
    )


@dataclass
class BlockedReason:
    kind: str  # duplicate | supplier | refused | other
    headline: str
    message: str
    this: Side | None = None
    other: Side | None = None
    duplicate_accounting_id: str = ""
    error_code: str = ""
    error_message: str = ""
    sent: dict | None = None


def last_refusal(invoice: Invoice):
    """The accounting system's latest refusal, if the latest send was refused."""
    attempt = invoice.attempts.order_by("-started_at", "-id").first()
    if attempt and attempt.result == attempt.Result.REJECTED:
        return attempt
    return None


def blocked_reasons(invoice: Invoice) -> list[BlockedReason]:
    """Why this invoice can't be registered, one entry per reason, in plain words."""
    data = invoice.data or {}
    number = data.get("invoice_number") or invoice.original_filename
    reasons = []
    checks = {c.number: c for c in invoice.checks.all()}

    duplicate = checks.get(8)
    if duplicate and not duplicate.passed:
        d = duplicate.details or {}
        other = None
        earlier = d.get("duplicate_invoice_id")
        accounting_id = d.get("duplicate_accounting_id") or ""
        match = Invoice.objects.filter(pk=earlier).first() if earlier else None
        if match is None and accounting_id:
            match = Invoice.objects.filter(accounting_id=accounting_id).first()
        if match is not None:
            label = (
                f"Already registered ({match.accounting_id})"
                if match.accounting_id
                else "Uploaded earlier"
            )
            other = _side(label, match)
        reasons.append(
            BlockedReason(
                "duplicate",
                "This invoice is already registered"
                if accounting_id
                else "This invoice was already uploaded",
                f"{invoice.original_filename} is a second copy of {number}. "
                "Registering it again would pay the supplier twice.",
                this=_side("This upload", invoice),
                other=other,
                duplicate_accounting_id=accounting_id,
            )
        )

    supplier = checks.get(7)
    if supplier and not supplier.passed and supplier.outcome == Outcome.CANNOT_REGISTER:
        name = data.get("supplier_name") or "This supplier"
        reg = data.get("registration_no")
        reasons.append(
            BlockedReason(
                "supplier",
                "Supplier not found",
                f"{name}{f' (registration number {reg})' if reg else ''} is not a supplier "
                "in the accounting system yet. Ask the person who manages suppliers to add "
                "it, then check again.",
            )
        )

    refusal = last_refusal(invoice)
    if refusal and not reasons:
        reasons.append(
            BlockedReason(
                "refused",
                "The accounting system refused it",
                f"{number} passed every check here, but the accounting system refused it.",
                error_code=refusal.error_code,
                error_message=refusal.error_message,
                sent=refusal.payload,
            )
        )

    if not reasons:
        reasons.append(BlockedReason("other", "Can’t register", _latest_reason(invoice)))
    return reasons


def other_blocked(invoice: Invoice) -> list[InvoiceRow]:
    others = Invoice.objects.filter(status=Status.CANNOT_REGISTER).exclude(pk=invoice.pk)
    return [to_row(o) for o in others.order_by("id")[:10]]
