from pathlib import Path

from django.conf import settings
from django.contrib import messages
from django.contrib.auth.decorators import login_not_required
from django.http import FileResponse, Http404
from django.shortcuts import redirect, render
from django.urls import reverse
from django.utils.decorators import method_decorator
from django.views.decorators.clickjacking import xframe_options_sameorigin
from django.views.decorators.http import require_POST
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.invoices import selectors
from apps.invoices.forms import UploadForm, fix_forms, fix_values
from apps.invoices.models import Batch, Invoice, Status
from apps.invoices.serializers import BatchProgressSerializer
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


def invoice_detail(request, pk: int):
    """Ready and Needs review invoices open the fix screen; the rest are read-only."""
    invoice = _get_invoice(pk)
    if request.method == "POST":
        return _fix_post(request, invoice)
    if is_editable(invoice):
        form, formset = fix_forms(invoice=invoice)
        return _render_fix(request, invoice, form, formset)
    return render(
        request,
        "invoices/detail.html",
        {
            "invoice": invoice,
            "row": selectors.to_row(invoice),
            "data": invoice.data,
            "checks": invoice.checks.all(),
            "history": invoice.history.order_by("id"),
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
            "busy": [r for r in rows if r.status in (Status.UPLOADED, Status.READING)],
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
            "corrections": invoice.corrections.all(),
            "history": invoice.history.order_by("id"),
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
    following = selectors.next_to_review(invoice)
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
