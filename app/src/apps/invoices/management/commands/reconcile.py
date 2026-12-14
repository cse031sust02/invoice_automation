"""Compare what this app registered with the accounting system's own list. Read-only.

Exit code 1 when anything differs, so it can run on a schedule and raise an alert.
"""

from datetime import date

from django.core.management.base import BaseCommand, CommandError

from apps.invoices.models import Invoice, Status
from apps.invoices.rules.reconcile import Record, reconcile
from integrations.accounting import AccountingError, get_client


def _date(value: str | None) -> date | None:
    return date.fromisoformat(value) if value else None


def ours() -> list[Record]:
    records = []
    for invoice in Invoice.objects.filter(status=Status.REGISTERED).order_by("id"):
        data = invoice.data or {}
        records.append(
            Record(
                accounting_id=invoice.accounting_id,
                partner_code=invoice.partner_code,
                invoice_number=data.get("invoice_number") or "",
                issue_date=_date(data.get("issue_date")),
                due_date=_date(data.get("due_date")),
                subtotal=data.get("subtotal"),
                total_amount=data.get("total"),
                line_count=len(data.get("lines", [])),
                label=invoice.original_filename,
            )
        )
    return records


def theirs() -> list[Record]:
    return [
        Record(
            accounting_id=r.accounting_id,
            partner_code=r.partner_code,
            invoice_number=r.invoice_number,
            issue_date=r.issue_date,
            due_date=r.due_date,
            subtotal=r.subtotal,
            total_amount=r.total_amount,
            line_count=r.line_count,
        )
        for r in get_client().list_invoices()
    ]


class Command(BaseCommand):
    help = "Check that every registered invoice matches the accounting system. Read-only."

    def handle(self, *args, **options):
        try:
            report = reconcile(ours(), theirs())
        except AccountingError as exc:
            raise CommandError(
                f"The accounting system can't be reached: {exc}", returncode=2
            ) from exc

        out = self.stdout.write
        out(f"Match: {len(report.matches)}")
        for r in report.only_theirs:
            out(
                f"In the accounting system but not registered here: {r.accounting_id} "
                f"{r.partner_code} {r.invoice_number} ¥{r.total_amount:,}"
            )
        for r in report.only_ours:
            out(
                f"Registered here but missing in the accounting system: {r.label} "
                f"({r.accounting_id}, {r.invoice_number})"
            )
        for d in report.differences:
            out(
                f"Different: {d.label} ({d.accounting_id}) {d.field}: "
                f"here {d.ours}, there {d.theirs}"
            )
        if not report.ok:
            raise CommandError("Records differ: see above.", returncode=1)
        out("Everything registered here matches the accounting system.")
