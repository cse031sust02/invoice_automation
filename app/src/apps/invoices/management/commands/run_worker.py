"""Background worker: reads and checks uploaded invoices, one at a time."""

import logging
import time

from django.conf import settings
from django.core.management.base import BaseCommand

from apps.invoices import selectors
from apps.invoices.models import Invoice, Status
from apps.invoices.services.pause import active_pause
from apps.invoices.services.reading import read_invoice
from apps.invoices.services.registration import resolve_stuck_registrations
from apps.invoices.services.status import set_status

log = logging.getLogger("worker")


class Command(BaseCommand):
    help = "Run the background worker loop."

    def add_arguments(self, parser):
        parser.add_argument("--once", action="store_true", help="Run one pass and exit.")

    def handle(self, *args, once=False, **options):
        log.info("Worker started (poll every %ss)", settings.WORKER_POLL_SECONDS)
        self.requeue_interrupted()
        resolve_stuck_registrations()
        while True:
            self.run_pass()
            if once:
                return
            time.sleep(settings.WORKER_POLL_SECONDS)

    def requeue_interrupted(self) -> None:
        """Invoices left in READING by a stopped worker go back to the queue."""
        for invoice in Invoice.objects.filter(status=Status.READING):
            set_status(invoice, Status.UPLOADED, reason="Worker restarted; reading again.")

    def run_pass(self) -> int:
        count = 0
        for invoice in selectors.invoices_waiting_to_be_read():
            if active_pause():
                break  # usage limit: read nothing until the pause ends
            count += 1
            try:
                read_invoice(invoice)
            except Exception as exc:  # one bad invoice must not stop the worker
                log.exception("Unexpected error reading %s", invoice.original_filename)
                invoice.refresh_from_db()
                if invoice.status == Status.READING:
                    invoice.read_error = f"Unexpected error: {exc}"
                    invoice.save(update_fields=["read_error", "updated_at"])
                    set_status(invoice, Status.READ_FAILED, reason=invoice.read_error)
        return count
