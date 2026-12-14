"""Upload every invoice in a folder as one batch, read and check it now, print the result."""

from pathlib import Path

from django.core.management.base import BaseCommand, CommandError

from apps.invoices.services.intake import create_batch, is_supported
from apps.invoices.services.reading import read_invoice


class Command(BaseCommand):
    help = "Read and check every invoice in a folder (foreground) and print each status."

    def add_arguments(self, parser):
        parser.add_argument("folder")

    def handle(self, *args, folder, **options):
        paths = sorted(p for p in Path(folder).iterdir() if is_supported(p.name))
        if not paths:
            raise CommandError(f"No PDF, JPG or PNG files in {folder}")

        batch = create_batch((p.name, p.read_bytes()) for p in paths)
        self.stdout.write(f"Batch {batch.pk}: {len(paths)} files\n")
        for invoice in batch.invoices.order_by("id"):
            read_invoice(invoice)
            invoice.refresh_from_db()
            reason = invoice.history.order_by("-id").first().reason
            self.stdout.write(f"{invoice.original_filename:<18} {invoice.status:<16} {reason}")

        counts: dict[str, int] = {}
        for status in batch.invoices.values_list("status", flat=True):
            counts[status] = counts.get(status, 0) + 1
        summary = ", ".join(f"{n} {s}" for s, n in sorted(counts.items()))
        self.stdout.write(f"\n{summary}")
