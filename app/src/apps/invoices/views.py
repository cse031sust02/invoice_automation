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
from apps.invoices.forms import UploadForm
from apps.invoices.models import Batch, Invoice, Status
from apps.invoices.serializers import BatchProgressSerializer
from apps.invoices.services.intake import create_batch
from apps.invoices.services.reading import CannotReadAgain, read_again
from apps.invoices.services.registration import register_invoices
from apps.invoices.services.system import system_status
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
    invoice = _get_invoice(pk)
    return render(
        request,
        "invoices/detail.html",
        {
            "invoice": invoice,
            "row": selectors.to_row(invoice),
            "data": invoice.data,
            "checks": invoice.checks.all(),
            "history": invoice.history.order_by("id"),
            "is_pdf": invoice.original_filename.lower().endswith(".pdf"),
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
