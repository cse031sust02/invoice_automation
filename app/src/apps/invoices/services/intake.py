"""Accept uploaded files and queue them for reading."""

import hashlib
from collections.abc import Iterable
from pathlib import Path

from django.core.files.base import ContentFile
from django.db import transaction

from apps.invoices.models import Batch, Invoice
from integrations.llm.base import MIME_TYPES


class UnsupportedFile(ValueError):
    pass


def is_supported(filename: str) -> bool:
    return Path(filename).suffix.lower() in MIME_TYPES


def create_batch(files: Iterable[tuple[str, bytes]]) -> Batch:
    """Save every (filename, content) as an UPLOADED invoice in one new batch."""
    files = list(files)
    unsupported = [name for name, _ in files if not is_supported(name)]
    if unsupported:
        raise UnsupportedFile(f"Only PDF, JPG and PNG files are accepted: {', '.join(unsupported)}")
    if not files:
        raise UnsupportedFile("No files to upload.")

    with transaction.atomic():
        batch = Batch.objects.create()
        for name, content in files:
            invoice = Invoice(
                batch=batch,
                original_filename=Path(name).name,
                sha256=hashlib.sha256(content).hexdigest(),
            )
            invoice.file.save(name, ContentFile(content), save=False)
            invoice.save()
    return batch
