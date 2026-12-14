import os
from dataclasses import dataclass
from pathlib import Path

from django.conf import settings
from django.contrib import messages
from django.contrib.auth import views as auth_views
from django.contrib.auth.decorators import login_not_required
from django.http import FileResponse, Http404
from django.shortcuts import redirect, render
from django.urls import reverse
from django.utils.decorators import method_decorator
from django.views.decorators.clickjacking import xframe_options_sameorigin
from django.views.decorators.http import require_POST
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.invoices import selectors, timeline
from apps.invoices.forms import UploadForm, fix_forms, fix_values
from apps.invoices.models import Batch, Invoice, Status
from apps.invoices.serializers import BatchProgressSerializer
from apps.invoices.services.blocked import NotBlocked, check_again, correct, discard_duplicate
from apps.invoices.services.checking import AccountingUnavailableForChecks
from apps.invoices.services.intake import create_batch
from apps.invoices.services.reading import CannotReadAgain, read_again
from apps.invoices.services.registration import register_invoices
from apps.invoices.services.review import (
    NotEditable,
    approve,
    is_editable,
    reject,
    save_corrections,
)
from apps.invoices.services.system import system_status
from integrations.accounting import AccountingError, get_client
from integrations.llm.base import MIME_TYPES


class LoginView(auth_views.LoginView):
    """Django's login, with the demo account filled in for local runs (DEBUG only)."""

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        username = os.environ.get("APP_USERNAME", "").strip()
        password = os.environ.get("APP_PASSWORD", "")
        if settings.DEBUG and settings.LOGIN_PREFILL and username and password:
            context["prefill"] = {"username": username, "password": password}
        return context


LIST_TABS = [
    (None, "All"),
    (Status.READY, "Ready"),
    (Status.NEEDS_REVIEW, "Needs review"),
    (Status.CANNOT_REGISTER, "Can’t register"),
    (Status.REGISTERED, "Registered"),
]


def _attention(counts: dict[str, int]) -> int:
    return counts[Status.NEEDS_REVIEW] + counts[Status.CANNOT_REGISTER]


def invoice_list(request):
    counts = selectors.status_counts()
    current = request.GET.get("status") or None
    tabs = [
        (value, label, counts[value] if value else sum(counts.values()))
        for value, label in LIST_TABS
    ]
    return render(
        request,
        "invoices/list.html",
        {
            "rows": selectors.invoice_rows(current),
            "counts": counts,
            "total": sum(counts.values()),
            "tabs": tabs,
            "current": current,
            "attention": _attention(counts),
            "accounting": system_status()["accounting_api"],
        },
    )


def _get_invoice(pk: int) -> Invoice:
    try:
        return selectors.invoice_detail(pk)
    except Invoice.DoesNotExist as exc:
        raise Http404("No such invoice") from exc


def _story(invoice: Invoice) -> dict:
    """The timeline and what people corrected, for every invoice page."""
    corrected = timeline.corrected_values(invoice)
    lines = (invoice.data or {}).get("lines", [])
    line_notes = []
    for i in range(len(lines)):
        notes = {
            path.rsplit(".", 1)[1]: value
            for path, value in corrected.items()
            if path.startswith(f"lines[{i}].")
        }
        whole = corrected.get(f"lines[{i}]")
        notes["added"] = whole if whole and whole.ai == "(empty)" else None
        line_notes.append(notes)
    removed = [
        value
        for path, value in corrected.items()
        if (m := timeline.LINE_PATH.match(path))
        and m[2] is None
        and int(m[1]) >= len(lines)
        and value.ai != "(empty)"
    ]
    ai_notes = {}
    for path, value in corrected.items():
        if m := timeline.LINE_PATH.match(path):
            if m[2]:
                ai_notes[f"lines-{m[1]}-{m[2]}"] = value
        elif m := timeline.TAX_PATH.match(path):
            short = "taxable" if m[2] == "taxable_amount" else "tax"
            ai_notes[f"{m[1].lower()}_{short}"] = value
        else:
            ai_notes[path] = value
    return {
        "timeline": timeline.invoice_timeline(invoice),
        "corrected": corrected,
        "line_notes": line_notes,
        "removed_lines": removed,
        "ai_notes": ai_notes,
    }


def invoice_detail(request, pk: int):
    """Ready and Needs review invoices open the fix screen; the rest are read-only."""
    invoice = _get_invoice(pk)
    if request.method == "POST":
        return _fix_post(request, invoice)
    if is_editable(invoice):
        form, formset = fix_forms(invoice=invoice)
        return _render_fix(request, invoice, form, formset)
    if invoice.status == Status.CANNOT_REGISTER:
        return _render_blocked(request, invoice)
    return render(
        request,
        "invoices/detail.html",
        {
            "invoice": invoice,
            "row": selectors.to_row(invoice),
            "data": invoice.data,
            "checks": invoice.checks.all(),
            **_story(invoice),
            "is_pdf": _is_pdf(invoice),
            "attention": _attention(selectors.status_counts()),
        },
    )


@xframe_options_sameorigin
def invoice_file(request, pk: int):
    invoice = _get_invoice(pk)
    suffix = Path(invoice.original_filename).suffix.lower()
    return FileResponse(
        invoice.file.open("rb"),
        content_type=MIME_TYPES.get(suffix, "application/octet-stream"),
        filename=invoice.original_filename,
        as_attachment=False,
    )


@method_decorator(login_not_required, name="dispatch")
class HealthView(APIView):
    authentication_classes = []
    permission_classes = []

    def get(self, request):
        body = system_status()
        return Response(body, status=200 if body["status"] == "ok" else 503)


# --- Upload and progress (SPEC-008b) ---


def upload(request):
    form = UploadForm(request.POST, request.FILES) if request.method == "POST" else UploadForm()
    if request.method == "POST":
        if form.is_valid():
            batch = create_batch(form.cleaned_data["files"])
            return redirect("batch-progress", pk=batch.pk)
        for error in form.errors.get("files", []):
            messages.error(request, error)
    return render(
        request,
        "invoices/upload.html",
        {
            "form": form,
            "max_files": settings.UPLOAD_MAX_FILES,
            "max_mb": settings.UPLOAD_MAX_BYTES // (1024 * 1024),
            "attention": _attention(selectors.status_counts()),
        },
    )


def _get_batch(pk: int) -> Batch:
    try:
        return Batch.objects.get(pk=pk)
    except Batch.DoesNotExist as exc:
        raise Http404("No such batch") from exc


def batch_progress(request, pk: int):
    batch = _get_batch(pk)
    progress = selectors.batch_progress(batch.pk)
    return render(
        request,
        "invoices/progress.html",
        {
            "batch": batch,
            "progress": progress,
            "rows": progress["invoices"],
            "attention": _attention(selectors.status_counts()),
        },
    )


class BatchProgressView(APIView):
    def get(self, request, pk: int):
        batch = _get_batch(pk)
        return Response(BatchProgressSerializer(selectors.batch_progress(batch.pk)).data)


# --- Confirm and register (SPEC-008c) ---

RESULT_KEY = "registration_result_{}"


def batch_confirm(request, pk: int):
    batch = _get_batch(pk)
    rows = selectors.batch_rows(batch.pk)
    ready = [r for r in rows if r.status == Status.READY]
    busy = [r for r in rows if r.status in (Status.UPLOADED, Status.READING)]
    result = (
        request.session.pop(RESULT_KEY.format(batch.pk), None) if "done" in request.GET else None
    )
    return render(
        request,
        "invoices/confirm.html",
        {
            "batch": batch,
            "ready": ready,
            "ready_total": sum(r.amount or 0 for r in ready),
            "review": [r for r in rows if r.status == Status.NEEDS_REVIEW],
            "blocked": [
                r for r in rows if r.status in (Status.CANNOT_REGISTER, Status.READ_FAILED)
            ],
            "busy": busy,
            "read_count": len(rows) - len(busy),
            "result": result,
            "attention": _attention(selectors.status_counts()),
        },
    )


@require_POST
def batch_register(request, pk: int):
    batch = _get_batch(pk)
    ids = [int(i) for i in request.POST.getlist("invoice") if i.isdigit()]
    # Only ticked, Ready invoices of this batch; anything else in the POST is ignored.
    invoices = list(
        Invoice.objects.filter(batch=batch, pk__in=ids, status=Status.READY).order_by("id")
    )
    if not invoices:
        messages.info(request, "Nothing was selected, so nothing was sent.")
        return redirect("batch-confirm", pk=batch.pk)

    results = register_invoices(invoices, actor=request.user.get_username())
    registered = [r for r in results if r.accounting_id]
    request.session[RESULT_KEY.format(batch.pk)] = {
        "registered": [
            {
                "id": r.invoice.pk,
                "number": (r.invoice.data or {}).get("invoice_number", ""),
                "accounting_id": r.accounting_id,
                "amount": (r.invoice.data or {}).get("total"),
            }
            for r in registered
        ],
        "registered_total": sum((r.invoice.data or {}).get("total") or 0 for r in registered),
        "not_registered": [
            {
                "id": r.invoice.pk,
                "number": (r.invoice.data or {}).get("invoice_number", ""),
                "reason": r.reason,
            }
            for r in results
            if not r.accounting_id
        ],
    }
    return redirect(f"{reverse('batch-confirm', args=[batch.pk])}?done=1")


@require_POST
def invoice_read_again(request, pk: int):
    invoice = _get_invoice(pk)
    try:
        read_again(invoice, actor=request.user.get_username())
    except CannotReadAgain as exc:
        messages.error(request, str(exc))
        return redirect("invoice-detail", pk=invoice.pk)
    messages.success(request, f"{invoice.original_filename} is back in the queue.")
    return redirect("batch-progress", pk=invoice.batch_id)


# --- Fix an invoice (SPEC-009) ---


def _is_pdf(invoice: Invoice) -> bool:
    return invoice.original_filename.lower().endswith(".pdf")


def _partners(cards) -> tuple[list, bool]:
    if not any(card.choose_supplier for card in cards):
        return [], False
    try:
        return sorted(get_client().list_partners(), key=lambda p: p.code), False
    except AccountingError:
        return [], True


def _render_fix(request, invoice: Invoice, form, formset, status: int = 200):
    cards = selectors.fix_cards(invoice)
    checks = list(invoice.checks.all())
    partners, partners_unavailable = _partners(cards)
    return render(
        request,
        "invoices/fix.html",
        {
            "invoice": invoice,
            "row": selectors.to_row(invoice),
            "data": invoice.data or {},
            "cards": cards,
            "highlight": sorted({f for card in cards if not card.answered for f in card.fields}),
            "checks": checks,
            "passed": sum(1 for c in checks if c.passed and not c.details.get("skipped")),
            "passed_checks": [c for c in checks if c.passed and not c.details.get("skipped")],
            "failed_checks": [c for c in checks if not c.passed],
            "skipped_checks": [c for c in checks if c.details.get("skipped")],
            "open_cards": [card for card in cards if not card.answered],
            "form": form,
            "formset": formset,
            "partners": partners,
            "partners_unavailable": partners_unavailable,
            **_story(invoice),
            "is_pdf": _is_pdf(invoice),
            "attention": _attention(selectors.status_counts()),
        },
        status=status,
    )


def _not_editable(request, invoice: Invoice):
    messages.error(
        request, f"This invoice is {invoice.get_status_display()}, so it can’t be changed here."
    )
    return redirect("invoice-detail", pk=invoice.pk)


def _go_to_next(invoice: Invoice):
    """The next invoice needing a person. From the fix screen: the next Needs review one.
    From a Can't register one: the next Can't register, then Needs review."""
    came_from_blocked = invoice.history.filter(
        from_status=Status.CANNOT_REGISTER, to_status=Status.REJECTED
    ).exists()
    order = (
        [Status.CANNOT_REGISTER, Status.NEEDS_REVIEW]
        if came_from_blocked
        else [Status.NEEDS_REVIEW]
    )
    for status in order:
        following = selectors.next_to_review(invoice, status)
        if following:
            return redirect("invoice-detail", pk=following.pk)
    return redirect("invoice-list")


def _fix_post(request, invoice: Invoice):
    if not is_editable(invoice):
        return _not_editable(request, invoice)
    form, formset = fix_forms(request.POST)
    if not (form.is_valid() and formset.is_valid()):
        messages.error(
            request, "Some values need fixing (see the marked fields). Nothing was saved."
        )
        return _render_fix(request, invoice, form, formset, status=400)

    actor = request.user.get_username()
    answers = {
        "handwriting_checked": form.cleaned_data["handwriting_checked"],
        "supplier_code": form.cleaned_data["supplier_code"],
    }
    values = fix_values(form, formset)
    try:
        if request.POST.get("action") == "approve":
            result = approve(invoice, values, actor, **answers)
        else:
            save_corrections(invoice, values, actor, **answers)
            result = None
    except NotEditable:
        invoice.refresh_from_db()
        return _not_editable(request, invoice)
    except AccountingUnavailableForChecks:
        messages.error(
            request,
            "The accounting system can’t be reached, so the checks can’t run. "
            "Nothing was saved. Try again in a moment.",
        )
        return _render_fix(request, invoice, form, formset, status=503)

    invoice.refresh_from_db()
    number = invoice.invoice_number or invoice.original_filename
    reason = selectors.to_row(invoice).reason
    if result and result.accounting_id:
        messages.success(request, f"{number} registered as {result.accounting_id}.")
        return _go_to_next(invoice)
    if result:
        messages.error(request, f"{number} was not registered: {result.reason}")
    elif request.POST.get("action") == "approve":
        messages.info(request, f"Saved, but not sent. {reason}")
    elif invoice.status == Status.READY:
        messages.success(request, "Saved. All checks pass: ready to approve.")
    else:
        messages.info(request, f"Saved. {invoice.get_status_display()}: {reason}")
    return redirect("invoice-detail", pk=invoice.pk)


@require_POST
def invoice_reject(request, pk: int):
    invoice = _get_invoice(pk)
    try:
        reject(invoice, request.user.get_username(), request.POST.get("reason", ""))
    except NotEditable:
        return _not_editable(request, invoice)
    except ValueError as exc:
        messages.error(request, str(exc))
        return redirect("invoice-detail", pk=invoice.pk)
    messages.success(request, f"{invoice.invoice_number or invoice.original_filename} rejected.")
    return _go_to_next(invoice)


# --- Can't register (SPEC-010) ---


def _accounting_side(reason) -> None:
    """A duplicate registered outside this app: show the accounting system's record."""
    if reason.kind != "duplicate" or reason.other or not reason.duplicate_accounting_id:
        return
    try:
        record = next(
            (
                r
                for r in get_client().list_invoices()
                if r.accounting_id == reason.duplicate_accounting_id
            ),
            None,
        )
    except AccountingError:
        return
    if record:
        reason.other = selectors.Side(
            f"Already registered ({record.accounting_id})",
            record.partner_code,
            record.invoice_number,
            record.issue_date.isoformat(),
            record.total_amount,
            accounting_id=record.accounting_id,
        )


def _render_blocked(request, invoice: Invoice):
    reasons = selectors.blocked_reasons(invoice)
    for reason in reasons:
        _accounting_side(reason)
    checks = list(invoice.checks.all())
    return render(
        request,
        "invoices/blocked.html",
        {
            "invoice": invoice,
            "row": selectors.to_row(invoice),
            "data": invoice.data or {},
            "reasons": reasons,
            "kinds": {r.kind for r in reasons},
            "checks": checks,
            "passed": sum(1 for c in checks if c.passed and not c.details.get("skipped")),
            "attempts": invoice.attempts.all(),
            "others": selectors.other_blocked(invoice),
            **_story(invoice),
            "is_pdf": _is_pdf(invoice),
            "attention": _attention(selectors.status_counts()),
        },
    )


def _not_blocked(request, invoice: Invoice, exc: Exception):
    messages.error(request, str(exc))
    return redirect("invoice-detail", pk=invoice.pk)


@require_POST
def invoice_check_again(request, pk: int):
    invoice = _get_invoice(pk)
    try:
        status = check_again(invoice, request.user.get_username())
    except NotBlocked as exc:
        return _not_blocked(request, invoice, exc)
    except AccountingUnavailableForChecks:
        messages.error(
            request, "The accounting system can’t be reached, so the checks can’t run. Try again."
        )
        return redirect("invoice-detail", pk=invoice.pk)
    invoice.refresh_from_db()
    reason = selectors.to_row(invoice).reason
    if status == Status.CANNOT_REGISTER:
        messages.info(request, f"Checked again: still can’t register. {reason}")
    elif status == Status.READY:
        messages.success(request, "Checked again: all checks pass. Ready to register.")
    else:
        messages.info(request, f"Checked again: needs review. {reason}")
    return redirect("invoice-detail", pk=invoice.pk)


@require_POST
def invoice_correct(request, pk: int):
    invoice = _get_invoice(pk)
    try:
        correct(invoice, request.user.get_username())
    except NotBlocked as exc:
        return _not_blocked(request, invoice, exc)
    messages.info(request, "Correct what was misread, then save. The checks decide again.")
    return redirect("invoice-detail", pk=invoice.pk)


@require_POST
def invoice_discard(request, pk: int):
    invoice = _get_invoice(pk)
    try:
        discard_duplicate(invoice, request.user.get_username())
    except NotBlocked as exc:
        return _not_blocked(request, invoice, exc)
    messages.success(
        request, f"{invoice.invoice_number or invoice.original_filename} discarded as a duplicate."
    )
    invoice.refresh_from_db()
    return _go_to_next(invoice)


# --- Activity log (SPEC-010b) ---

LOG_PAGE_SIZE = 50


@dataclass
class _LogPage:
    number: int
    num_pages: int

    @property
    def has_previous(self) -> bool:
        return self.number > 1

    @property
    def has_next(self) -> bool:
        return self.number < self.num_pages

    @property
    def previous_page_number(self) -> int:
        return self.number - 1

    @property
    def next_page_number(self) -> int:
        return self.number + 1


def registration_log(request):
    """Everything that happened, newest first. The Invoices page shows where things are now."""
    kind = request.GET.get("kind")
    kind = kind if kind in timeline.ACTIVITY_FILTERS else None
    query = request.GET.get("q", "").strip()
    counts = timeline.activity_counts(query)
    num_pages = max(1, -(-counts[kind] // LOG_PAGE_SIZE))
    try:
        number = min(max(1, int(request.GET.get("page", 1))), num_pages)
    except ValueError:
        number = 1
    events, _total = timeline.activity(kind, query, (number - 1) * LOG_PAGE_SIZE, LOG_PAGE_SIZE)
    tabs = [(None, "Everything")] + list(timeline.ACTIVITY_FILTERS.items())
    return render(
        request,
        "invoices/log.html",
        {
            "events": events,
            "page": _LogPage(number, num_pages),
            "kind": kind,
            "query": query,
            "tabs": [(value, label, counts[value]) for value, label in tabs],
            "attention": _attention(selectors.status_counts()),
        },
    )
