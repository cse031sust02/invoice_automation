"""Register the Ready invoices after the person running the command confirms."""

import getpass

from django.core.management.base import BaseCommand, CommandError

from apps.invoices import selectors
from apps.invoices.rules.normalize import invoice_from_data
from apps.invoices.services.registration import register_invoices


class Command(BaseCommand):
    help = "List Ready invoices, ask for confirmation, and register them."

    def add_arguments(self, parser):
        parser.add_argument("--batch", type=int, help="Only this batch.")
        parser.add_argument("--yes", action="store_true", help="Do not ask (scripted demos).")

    def handle(self, *args, batch=None, yes=False, **options):
        invoices = list(selectors.ready_invoices(batch))
        if not invoices:
            self.stdout.write("Nothing to register: no Ready invoices.")
            return

        total = 0
        for invoice in invoices:
            data = invoice_from_data(invoice.data)
            total += data.total
            self.stdout.write(
                f"  {invoice.original_filename:<18} {data.supplier_name:<30} "
                f"{data.invoice_number:<14} ¥{data.total:>12,}"
            )
        question = f"Register {len(invoices)} invoices · ¥{total:,}? [y/N] "
        if not yes and input(question).strip().lower() not in {"y", "yes"}:
            raise CommandError("Nothing was sent.")

        results = register_invoices(invoices, actor=f"cli:{getpass.getuser()}")
        registered = [r for r in results if r.accounting_id]
        for r in results:
            self.stdout.write(f"{r.invoice.original_filename:<18} {r.status:<16} {r.reason}")
        registered_total = sum(invoice_from_data(r.invoice.data).total for r in registered)
        self.stdout.write(f"\nRegistered {len(registered)} invoices · ¥{registered_total:,}")
