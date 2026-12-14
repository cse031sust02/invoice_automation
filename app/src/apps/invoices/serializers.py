from rest_framework import serializers

from apps.invoices.models import Status
from apps.invoices.selectors import InvoiceRow


def stage(row: InvoiceRow) -> str:
    """Where the file is in the pipeline, for the progress page."""
    if row.status == Status.UPLOADED:
        return "waiting"
    if row.status == Status.READING:
        return "checking" if row.invoice.data else "reading"
    return "done"


class ProgressRowSerializer(serializers.Serializer):
    id = serializers.IntegerField()
    filename = serializers.CharField(source="invoice.original_filename")
    status = serializers.CharField()
    status_label = serializers.CharField(source="invoice.get_status_display")
    stage = serializers.SerializerMethodField()
    invoice_number = serializers.CharField()
    supplier = serializers.CharField()
    amount = serializers.IntegerField(allow_null=True)
    reason = serializers.CharField()
    queue_position = serializers.SerializerMethodField()
    preview_kind = serializers.SerializerMethodField()

    def get_stage(self, row: InvoiceRow) -> str:
        return stage(row)

    def get_queue_position(self, row: InvoiceRow) -> int | None:
        return self.context.get("positions", {}).get(row.id)

    def get_preview_kind(self, row: InvoiceRow) -> str:
        return preview_kind(row.invoice.original_filename)


class CurrentSerializer(serializers.Serializer):
    id = serializers.IntegerField()
    filename = serializers.CharField()
    stage = serializers.CharField()
    seconds = serializers.IntegerField()


class BatchProgressSerializer(serializers.Serializer):
    id = serializers.IntegerField()
    total = serializers.IntegerField()
    done = serializers.IntegerField()
    counts = serializers.DictField(child=serializers.IntegerField())
    current = CurrentSerializer(allow_null=True)
    avg_seconds = serializers.IntegerField(allow_null=True)
    eta_seconds = serializers.IntegerField(allow_null=True)
    waiting_to_start = serializers.BooleanField()
    paused_until = serializers.DateTimeField(allow_null=True)
    pause_reason = serializers.CharField(allow_blank=True)
    invoices = serializers.SerializerMethodField()

    def get_invoices(self, progress: dict) -> list:
        context = {"positions": progress["positions"]}
        return ProgressRowSerializer(progress["invoices"], many=True, context=context).data


def preview_kind(filename: str) -> str:
    return "pdf" if filename.lower().endswith(".pdf") else "image"
