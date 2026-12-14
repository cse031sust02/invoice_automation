"""What happened to an invoice, in plain words: one event per thing that happened.

Built from the records the app already keeps (status changes, corrections, decisions, sends
and the AI reading), so the story of an invoice can be read top to bottom: uploaded, read,
checked, corrected by whom, checked again, sent, registered.
"""

import json
import re
from dataclasses import dataclass
from datetime import datetime
from itertools import chain

from django.db.models import Q, QuerySet

from apps.invoices.models import (
    Correction,
    Decision,
    Extraction,
    Invoice,
    RegistrationAttempt,
    Status,
    StatusChange,
)

SYSTEM = StatusChange.SYSTEM

HEADER_LABELS = {
    "supplier_name": "Supplier",
    "registration_no": "Registration no.",
    "invoice_number": "Invoice number",
    "issue_date": "Issue date",
    "due_date": "Due date",
    "subtotal": "Subtotal",
    "tax_total": "Tax",
    "total": "Total",
}
LINE_LABELS = {
    "description": "description",
    "quantity": "quantity",
    "unit": "unit",
    "unit_price": "unit price",
    "amount": "amount",
    "tax_code": "tax rate",
}
MONEY = {"subtotal", "tax_total", "total", "unit_price", "amount", "taxable_amount", "tax"}
LINE_PATH = re.compile(r"^lines\[(\d+)\](?:\.(\w+))?$")
TAX_PATH = re.compile(r"^tax_breakdown\.(T\d\d)\.(\w+)$")
TAX_RATES = {"T10": "10%", "T08": "8%"}


# --- Kinds, used for filtering and colour ---
REGISTERED = "registered"
PERSON = "person"  # a correction or a decision
PROBLEM = "problem"
REJECTED = "rejected"
PROGRESS = "progress"


@dataclass
class Event:
    time: datetime
    actor: str
    kind: str
    title: str
    detail: str = ""
    invoice: Invoice | None = None


# --- Field names and values ---------------------------------------------------------------


def field_label(path: str) -> str:
    if path in HEADER_LABELS:
        return HEADER_LABELS[path]
    if match := LINE_PATH.match(path):
        line = int(match[1]) + 1
        return f"Line {line} {LINE_LABELS.get(match[2], match[2])}" if match[2] else f"Line {line}"
    if match := TAX_PATH.match(path):
        what = "taxable amount" if match[2] == "taxable_amount" else "tax"
        return f"{TAX_RATES.get(match[1], match[1])} {what}"
    return path


def value_text(path: str, raw: str) -> str:
    """A stored correction value, as a person would write it."""
    if raw in ("", "None"):
        return "(empty)"
    last = path.rsplit(".", 1)[-1]
    if last in MONEY and re.fullmatch(r"-?\d+", raw):
        return f"¥{int(raw):,}"
    if last == "tax_code":
        return TAX_RATES.get(raw, raw)
    if LINE_PATH.match(path) and not LINE_PATH.match(path)[2]:
        try:
            line = json.loads(raw)
        except ValueError:
            return raw
        amount = line.get("amount")
        return f"{line.get('description') or '(no description)'}" + (
            f" · ¥{amount:,}" if isinstance(amount, int) else ""
        )
    return raw


# --- One record → one event ---------------------------------------------------------------


def _status_event(change: StatusChange) -> Event | None:
    to, before, person = change.to_status, change.from_status, change.actor != SYSTEM
    reason = change.reason
    if to in (Status.READING, Status.REGISTERING):
        return None  # shown as "Read by AI" and "Sent to the accounting system"
    again = "Checked again" if person and before != Status.READING else "Checked"
    if to == Status.READY:
        if before == Status.REGISTERING:
            title, kind = "Not sent", PROBLEM
        else:
            title, kind, reason = f"{again}: all checks passed → Ready", PROGRESS, ""
    elif to == Status.NEEDS_REVIEW:
        if before == Status.CANNOT_REGISTER and person:
            title, kind = "Opened for correction", PERSON
        elif before == Status.REGISTERING:
            title, kind = "Refused by the accounting system → Needs review", PROBLEM
        else:
            title, kind = f"{again}: needs review", PROBLEM
    elif to == Status.CANNOT_REGISTER:
        if before == Status.REGISTERING:
            title = "Refused by the accounting system → Can’t register"
        else:
            title = f"{again}: can’t register"
        kind = PROBLEM
    elif to == Status.READ_FAILED:
        title, kind = "Could not be read", PROBLEM
    elif to == Status.UPLOADED:
        again_read = before == Status.READ_FAILED
        title = "Sent back to be read again" if again_read else "Back in the queue"
        kind = PROGRESS
    elif to == Status.REGISTERED:
        title, kind = reason.rstrip(".") or "Registered", REGISTERED
        reason = ""
    elif to == Status.REJECTED:
        title, kind = "Rejected", REJECTED
    else:
        title, kind = change.get_to_status_display(), PROGRESS
    return Event(change.created_at, change.actor, kind, title, reason, change.invoice)


def _correction_event(c: Correction) -> Event:
    label = field_label(c.field)
    if c.field.startswith("lines[") and "." not in c.field:
        if not c.old_value:
            title, detail = f"Added {label.lower()}", value_text(c.field, c.new_value)
        else:
            title, detail = f"Removed {label.lower()}", value_text(c.field, c.old_value)
    else:
        title = f"Corrected {label}"
        detail = f"{value_text(c.field, c.old_value)} → {value_text(c.field, c.new_value)}"
    return Event(c.created_at, c.actor, PERSON, title, detail, c.invoice)


def _decision_event(d: Decision) -> Event:
    detail = ""
    if d.kind == Decision.Kind.HANDWRITING_CONFIRMED:
        detail = "Checked the handwritten note against the original invoice."
    elif d.kind == Decision.Kind.SUPPLIER_CHOSEN:
        detail = f"Partner {d.value}"
    return Event(d.created_at, d.actor, PERSON, d.get_kind_display(), detail, d.invoice)


def _attempt_event(a: RegistrationAttempt) -> Event:
    R = RegistrationAttempt.Result
    if a.kind == RegistrationAttempt.Kind.LOOKUP:
        title = "Looked up in the accounting system"
        detail = {
            R.RECOVERED: f"Found as {a.accounting_id}: the earlier send had arrived.",
            R.NOT_FOUND: "Not there: the earlier send never arrived.",
        }.get(a.result, a.error_message or a.get_result_display())
        kind = PROGRESS
    else:
        title = "Sent to the accounting system"
        detail = {
            R.REGISTERED: f"Accepted as {a.accounting_id}.",
            R.REJECTED: f"Refused: {a.error_code} {a.error_message}".strip(),
            R.UNKNOWN: "No answer in time. It was looked up before any resend.",
            R.UNAVAILABLE: "The accounting system was unavailable. Nothing was registered.",
        }.get(a.result, "Waiting for the answer.")
        kind = REGISTERED if a.result == R.REGISTERED else PROBLEM if a.result else PROGRESS
    return Event(a.started_at, a.actor, kind, title, detail, a.invoice)


def _read_event(e: Extraction) -> Event:
    seconds = f", {e.duration_ms / 1000:.1f} s" if e.duration_ms else ""
    return Event(
        e.created_at,
        SYSTEM,
        PROGRESS,
        "Read by AI",
        f"{e.model or e.provider}{seconds}. Every value is then checked by code.",
        e.invoice,
    )


# --- One invoice ------------------------------------------------------------------------


def invoice_timeline(invoice: Invoice) -> list[Event]:
    """Everything that happened to this invoice, oldest first."""
    events = [
        Event(
            invoice.created_at,
            SYSTEM,
            PROGRESS,
            "Uploaded",
            f"{invoice.original_filename} in batch {invoice.batch_id}.",
            invoice,
        )
    ]
    events += [_read_event(e) for e in invoice.extractions.all()]
    events += filter(None, (_status_event(c) for c in invoice.history.all()))
    events += [_correction_event(c) for c in invoice.corrections.all()]
    events += [_decision_event(d) for d in invoice.decisions.all()]
    events += [_attempt_event(a) for a in invoice.attempts.all()]
    return sorted(events, key=lambda e: e.time)


@dataclass(frozen=True)
class CorrectedValue:
    ai: str  # what the AI read, as text
    by: str


def corrected_values(invoice: Invoice) -> dict[str, CorrectedValue]:
    """Field path → what the AI first read and who corrected it (fields changed since)."""
    out: dict[str, CorrectedValue] = {}
    first: dict[str, str] = {}
    for c in invoice.corrections.order_by("created_at", "id"):
        first.setdefault(c.field, c.old_value)
        out[c.field] = CorrectedValue(value_text(c.field, first[c.field]), c.actor)
    return out


# --- Every invoice: the activity log -------------------------------------------------------

ACTIVITY_FILTERS = {
    "registered": "Registered",
    "person": "Corrections & decisions",
    "problem": "Problems",
    "rejected": "Rejected",
}


_opened_for_correction = (
    Q(from_status=Status.CANNOT_REGISTER) & Q(to_status=Status.NEEDS_REVIEW) & ~Q(actor=SYSTEM)
)


def _sources(kind: str | None, invoices: QuerySet | None):
    """(queryset, converter, time field) per record type, filtered for `kind`."""
    changes = StatusChange.objects.exclude(to_status__in=[Status.READING, Status.REGISTERING])
    attempts = RegistrationAttempt.objects.exclude(result=RegistrationAttempt.Result.REGISTERED)
    corrections, decisions = Correction.objects.all(), Decision.objects.all()
    problem_statuses = [Status.NEEDS_REVIEW, Status.CANNOT_REGISTER, Status.READ_FAILED]
    if kind == "registered":
        sources = [(changes.filter(to_status=Status.REGISTERED), _status_event, "created_at")]
    elif kind == "person":
        sources = [
            (corrections, _correction_event, "created_at"),
            (decisions, _decision_event, "created_at"),
            (changes.filter(_opened_for_correction), _status_event, "created_at"),
        ]
    elif kind == "problem":
        sources = [
            (
                changes.filter(to_status__in=problem_statuses).exclude(_opened_for_correction),
                _status_event,
                "created_at",
            ),
            (
                attempts.filter(
                    result__in=[
                        RegistrationAttempt.Result.REJECTED,
                        RegistrationAttempt.Result.UNKNOWN,
                        RegistrationAttempt.Result.UNAVAILABLE,
                    ]
                ),
                _attempt_event,
                "started_at",
            ),
        ]
    elif kind == "rejected":
        sources = [(changes.filter(to_status=Status.REJECTED), _status_event, "created_at")]
    else:
        sources = [
            (changes, _status_event, "created_at"),
            (corrections, _correction_event, "created_at"),
            (decisions, _decision_event, "created_at"),
            (attempts, _attempt_event, "started_at"),
        ]
    if invoices is not None:
        sources = [(qs.filter(invoice__in=invoices), conv, t) for qs, conv, t in sources]
    return [
        (qs.select_related("invoice").order_by(f"-{t}", "-id"), conv, t) for qs, conv, t in sources
    ]


def search(query: str) -> QuerySet | None:
    query = (query or "").strip()
    if not query:
        return None
    return Invoice.objects.filter(
        Q(original_filename__icontains=query)
        | Q(invoice_number__icontains=query)
        | Q(accounting_id__iexact=query)
    )


def activity(
    kind: str | None = None, query: str = "", offset: int = 0, limit: int = 50
) -> tuple[list[Event], int]:
    """Events across all invoices, newest first: one page of them, and how many in total."""
    sources = _sources(kind if kind in ACTIVITY_FILTERS else None, search(query))
    total = sum(qs.count() for qs, _conv, _t in sources)
    window = offset + limit
    events = [
        e
        for e in chain.from_iterable(
            (conv(record) for record in qs[:window]) for qs, conv, _t in sources
        )
        if e is not None
    ]
    events.sort(key=lambda e: e.time, reverse=True)
    return events[offset:window], total


def activity_counts(query: str = "") -> dict[str | None, int]:
    invoices = search(query)
    return {
        kind: sum(qs.count() for qs, _conv, _t in _sources(kind, invoices))
        for kind in [None, *ACTIVITY_FILTERS]
    }
