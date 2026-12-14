import uuid
from pathlib import Path

from django.db import models


class Status(models.TextChoices):
    UPLOADED = "UPLOADED", "Uploaded"
    READING = "READING", "Reading"
    READY = "READY", "Ready"
    NEEDS_REVIEW = "NEEDS_REVIEW", "Needs review"
    CANNOT_REGISTER = "CANNOT_REGISTER", "Can't register"
    READ_FAILED = "READ_FAILED", "Read failed"
    REGISTERING = "REGISTERING", "Registering"
    REGISTERED = "REGISTERED", "Registered"
    REJECTED = "REJECTED", "Rejected"


class Outcome(models.TextChoices):
    NEEDS_REVIEW = "NEEDS_REVIEW", "Needs review"
    CANNOT_REGISTER = "CANNOT_REGISTER", "Can't register"


def upload_path(invoice: "Invoice", filename: str) -> str:
    """Generated name; the original name is kept only as data."""
    return f"invoices/{uuid.uuid4().hex}{Path(filename).suffix.lower()}"


class Batch(models.Model):
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self) -> str:
        return f"Batch {self.pk}"


class Invoice(models.Model):
    batch = models.ForeignKey(Batch, on_delete=models.PROTECT, related_name="invoices")
    file = models.FileField(upload_to=upload_path)
    original_filename = models.CharField(max_length=255)
    sha256 = models.CharField(max_length=64, db_index=True)
    status = models.CharField(
        max_length=20, choices=Status.choices, default=Status.UPLOADED, db_index=True
    )
    # Current normalized values: what is checked, edited and registered.
    data = models.JSONField(null=True, blank=True)
    # Copied out of `data` so duplicate lookups are one indexed query.
    partner_code = models.CharField(max_length=20, blank=True, db_index=True)
    invoice_number = models.CharField(max_length=100, blank=True, db_index=True)
    accounting_id = models.CharField(max_length=20, blank=True)
    read_error = models.TextField(blank=True)
    # Decisions a person made instead of a check, with who made them (SPEC-009).
    reviews = models.JSONField(default=dict, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["id"]

    def __str__(self) -> str:
        return f"{self.original_filename} ({self.status})"


class Extraction(models.Model):
    """Every LLM answer, kept for audit and cost."""

    invoice = models.ForeignKey(Invoice, on_delete=models.CASCADE, related_name="extractions")
    provider = models.CharField(max_length=30)
    model = models.CharField(max_length=100)
    raw = models.JSONField()
    input_tokens = models.PositiveIntegerField(default=0)
    output_tokens = models.PositiveIntegerField(default=0)
    duration_ms = models.PositiveIntegerField(default=0)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at", "-id"]

    def __str__(self) -> str:
        return f"{self.provider}/{self.model} for invoice {self.invoice_id}"


class CheckResult(models.Model):
    """Result of the latest check run. Replaced on every run."""

    invoice = models.ForeignKey(Invoice, on_delete=models.CASCADE, related_name="checks")
    number = models.PositiveSmallIntegerField()
    name = models.CharField(max_length=50)
    passed = models.BooleanField()
    outcome = models.CharField(max_length=20, choices=Outcome.choices, blank=True)
    message = models.TextField()
    details = models.JSONField(default=dict, blank=True)

    class Meta:
        ordering = ["number"]
        constraints = [
            models.UniqueConstraint(fields=["invoice", "number"], name="one_result_per_check")
        ]

    def __str__(self) -> str:
        return f"Check {self.number} {'passed' if self.passed else 'failed'}"


class StatusChange(models.Model):
    """The registration log. Rows are only ever added."""

    SYSTEM = "system"

    invoice = models.ForeignKey(Invoice, on_delete=models.CASCADE, related_name="history")
    from_status = models.CharField(max_length=20, choices=Status.choices, blank=True)
    to_status = models.CharField(max_length=20, choices=Status.choices)
    actor = models.CharField(max_length=150, default=SYSTEM)
    reason = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at", "-id"]

    def __str__(self) -> str:
        return f"{self.from_status or '-'} → {self.to_status} by {self.actor}"


class RegistrationAttempt(models.Model):
    """One POST /invoices, or one lookup after an unknown outcome."""

    class Result(models.TextChoices):
        REGISTERED = "registered", "Registered"
        RECOVERED = "recovered", "Found after a timeout"
        REJECTED = "rejected", "Rejected by the accounting system"
        UNAVAILABLE = "unavailable", "Accounting system unavailable"
        UNKNOWN = "unknown", "Outcome unknown"
        NOT_FOUND = "not_found", "Not found in the accounting system"

    class Kind(models.TextChoices):
        SEND = "send", "Send"
        LOOKUP = "lookup", "Lookup"

    invoice = models.ForeignKey(Invoice, on_delete=models.CASCADE, related_name="attempts")
    kind = models.CharField(max_length=10, choices=Kind.choices, default=Kind.SEND)
    actor = models.CharField(max_length=150)
    payload = models.JSONField()
    result = models.CharField(max_length=20, choices=Result.choices, blank=True)
    accounting_id = models.CharField(max_length=20, blank=True)
    error_code = models.CharField(max_length=40, blank=True)
    error_message = models.TextField(blank=True)
    started_at = models.DateTimeField(auto_now_add=True)
    finished_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-started_at", "-id"]

    def __str__(self) -> str:
        return f"{self.kind} {self.result or 'pending'} for invoice {self.invoice_id}"


class ReaderPause(models.Model):
    """One row. Set when the AI provider's usage limit is hit; the worker waits until then."""

    paused_until = models.DateTimeField(null=True, blank=True)
    reason = models.TextField(blank=True)
    consecutive = models.PositiveIntegerField(default=0)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self) -> str:
        return f"Paused until {self.paused_until}" if self.paused_until else "Not paused"


class Correction(models.Model):
    """One field a person changed. The LLM's answer stays untouched in Extraction."""

    invoice = models.ForeignKey(Invoice, on_delete=models.CASCADE, related_name="corrections")
    field = models.CharField(max_length=60)
    old_value = models.TextField(blank=True)
    new_value = models.TextField(blank=True)
    actor = models.CharField(max_length=150)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at", "-id"]

    def __str__(self) -> str:
        return f"{self.field}: {self.old_value} → {self.new_value} by {self.actor}"


class Decision(models.Model):
    """A question a person answered instead of a check (SPEC-009), with when and who."""

    class Kind(models.TextChoices):
        HANDWRITING_CONFIRMED = "handwriting_confirmed", "Confirmed the handwritten change"
        HANDWRITING_WITHDRAWN = "handwriting_withdrawn", "Withdrew the handwriting confirmation"
        SUPPLIER_CHOSEN = "supplier_chosen", "Chose the supplier"
        SUPPLIER_CLEARED = "supplier_cleared", "Cleared the supplier choice"

    invoice = models.ForeignKey(Invoice, on_delete=models.CASCADE, related_name="decisions")
    kind = models.CharField(max_length=30, choices=Kind.choices)
    value = models.CharField(max_length=60, blank=True)  # e.g. the partner code chosen
    actor = models.CharField(max_length=150)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at", "-id"]

    def __str__(self) -> str:
        return f"{self.get_kind_display()} {self.value} by {self.actor}".replace("  ", " ")
