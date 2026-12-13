"""Background worker. Picks up uploaded invoices and reads them (from SPEC-004 on)."""

import logging
import time

from django.conf import settings
from django.core.management.base import BaseCommand

log = logging.getLogger("worker")


class Command(BaseCommand):
    help = "Run the background worker loop."

    def add_arguments(self, parser):
        parser.add_argument("--once", action="store_true", help="Run one pass and exit.")

    def handle(self, *args, once=False, **options):
        log.info("Worker started (poll every %ss)", settings.WORKER_POLL_SECONDS)
        while True:
            self.run_pass()
            if once:
                return
            time.sleep(settings.WORKER_POLL_SECONDS)

    def run_pass(self) -> None:
        log.debug("Worker heartbeat: nothing to do yet")
