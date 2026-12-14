"""What reading invoices costs and takes: from the database, or the 12 recorded real readings."""

import json
from pathlib import Path

from django.conf import settings
from django.core.management.base import BaseCommand

from apps.invoices.models import Extraction
from apps.invoices.rules.usage import Prices, Reading, summarize


def from_database() -> list[Reading]:
    return [
        Reading(e.invoice.original_filename, e.input_tokens, e.output_tokens, e.duration_ms / 1000)
        for e in Extraction.objects.select_related("invoice")
        .exclude(provider="replay")
        .order_by("id")
    ]


def from_recordings(folder: Path) -> list[Reading]:
    readings = []
    for path in sorted(folder.glob("*.json")):
        data = json.loads(path.read_text(encoding="utf-8"))
        readings.append(
            Reading(
                data.get("filename", path.stem),
                int(data.get("input_tokens") or 0),
                int(data.get("output_tokens") or 0),
                (data.get("duration_ms") or 0) / 1000,
            )
        )
    return sorted(readings, key=lambda r: r.name)


class Command(BaseCommand):
    help = "Tokens, time and cost per invoice, and the monthly cost at a given volume."

    def add_arguments(self, parser):
        parser.add_argument(
            "--recordings",
            action="store_true",
            help="Use the recorded real readings instead of the database.",
        )
        parser.add_argument("--per-month", type=int, default=1000, help="Invoices per month.")

    def handle(self, *args, recordings=False, per_month=1000, **options):
        if recordings:
            readings, source = from_recordings(settings.LLM_RECORDINGS_DIR), "recorded readings"
        else:
            readings, source = from_database(), "readings in the database"
        if not readings:
            self.stdout.write(
                f"No {source} with usage data yet. (Replayed readings are not counted: "
                "they cost nothing.) Try --recordings."
            )
            return

        prices = Prices(settings.LLM_PRICE_INPUT_PER_MTOK, settings.LLM_PRICE_OUTPUT_PER_MTOK)
        usage = summarize(readings, prices, per_month)
        out = self.stdout.write
        out(f"Usage from {usage.count} {source}\n")
        out(f"{'Invoice':<18} {'Tokens in':>10} {'Tokens out':>11} {'Seconds':>8} {'Cost USD':>10}")
        for r in readings:
            out(
                f"{r.name:<18} {r.input_tokens:>10,} {r.output_tokens:>11,} "
                f"{r.seconds:>8.1f} {prices.cost(r):>10.5f}"
            )
        out("")
        out(
            f"Prices used: ${prices.input_per_mtok:.2f} in / ${prices.output_per_mtok:.2f} out "
            "per 1M tokens (output includes thinking tokens)"
        )
        out(
            f"Median: {usage.input_tokens_median:,.0f} tokens in, "
            f"{usage.output_tokens_median:,.0f} out, {usage.seconds_median:.1f} s "
            f"(slowest {usage.seconds_max:.1f} s)"
        )
        out(
            f"Cost per invoice: ${usage.cost_per_invoice:.4f} on average "
            f"(most expensive ${usage.cost_max:.4f}); "
            f"{usage.output_share:.0%} of it is output tokens"
        )
        out(f"Cost at {usage.per_month:,} invoices a month: ${usage.cost_per_month:.2f}")
