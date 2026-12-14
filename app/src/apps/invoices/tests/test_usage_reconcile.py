"""SPEC-012a: usage report and reconcile."""

import io
import json
from datetime import date

import pytest
from django.core.management import CommandError, call_command

from apps.invoices.models import Extraction, Invoice, Status
from apps.invoices.rules.reconcile import Record, reconcile
from apps.invoices.rules.usage import Prices, Reading, summarize
from apps.invoices.services.registration import register_invoices
from conftest import MOCK_API_KEY
from integrations.accounting import AccountingClient, InvoiceLine, InvoicePayload

PRICES = Prices(1.50, 7.50)


def _run(*args) -> str:
    out = io.StringIO()
    call_command(*args, stdout=out)
    return out.getvalue()


# --- usage: pure --------------------------------------------------------------------------


def test_cost_of_one_reading():
    # 1,000 in at $1.50/M + 2,000 out at $7.50/M = 0.0015 + 0.015
    assert PRICES.cost(Reading("a", 1000, 2000, 5)) == pytest.approx(0.0165)


def test_summary():
    readings = [
        Reading("a", 1000, 1000, 10),
        Reading("b", 2000, 3000, 30),
        Reading("c", 1500, 2000, 20),
    ]
    usage = summarize(readings, PRICES, per_month=1000)
    assert usage.count == 3
    assert usage.input_tokens_median == 1500
    assert usage.output_tokens_median == 2000
    assert (usage.seconds_median, usage.seconds_max) == (20, 30)
    costs = [PRICES.cost(r) for r in readings]
    assert usage.cost_per_invoice == pytest.approx(sum(costs) / 3)
    assert usage.cost_max == pytest.approx(max(costs))
    assert usage.cost_per_month == pytest.approx(sum(costs) / 3 * 1000)
    assert 0.8 < usage.output_share < 1


def test_summary_needs_readings():
    with pytest.raises(ValueError):
        summarize([], PRICES)


# --- usage: command -----------------------------------------------------------------------


def test_report_from_the_recordings(settings):
    settings.LLM_PRICE_INPUT_PER_MTOK, settings.LLM_PRICE_OUTPUT_PER_MTOK = 1.50, 7.50
    text = _run("usage_report", "--recordings")
    assert "Usage from 12 recorded readings" in text
    assert "invoice_01.pdf" in text and "invoice_12.jpg" in text
    assert "Prices used: $1.50 in / $7.50 out per 1M tokens" in text
    assert "Cost at 1,000 invoices a month: $" in text


def test_prices_and_volume_are_settings(settings, tmp_path):
    settings.LLM_RECORDINGS_DIR = tmp_path
    (tmp_path / "x.json").write_text(
        json.dumps(
            {
                "filename": "x.pdf",
                "input_tokens": 1_000_000,
                "output_tokens": 0,
                "duration_ms": 2000,
            }
        )
    )
    settings.LLM_PRICE_INPUT_PER_MTOK, settings.LLM_PRICE_OUTPUT_PER_MTOK = 2.0, 10.0
    text = _run("usage_report", "--recordings", "--per-month", "500")
    assert "Cost per invoice: $2.0000" in text
    assert "Cost at 500 invoices a month: $1000.00" in text


@pytest.mark.django_db
def test_report_from_the_database(samples_read):
    # Replayed readings cost nothing and are left out.
    assert "No readings in the database" in _run("usage_report")
    invoice = Invoice.objects.get(original_filename="invoice_01.pdf")
    Extraction.objects.create(
        invoice=invoice,
        provider="gemini",
        model="gemini-3.6-flash",
        raw={},
        input_tokens=1000,
        output_tokens=2000,
        duration_ms=5000,
    )
    text = _run("usage_report")
    assert "Usage from 1 readings in the database" in text
    assert "invoice_01.pdf" in text


# --- reconcile: pure ----------------------------------------------------------------------


def _record(accounting_id="ACC-0001", **changes) -> Record:
    values = dict(
        accounting_id=accounting_id,
        partner_code="P-1001",
        invoice_number="YM-1",
        issue_date=date(2026, 1, 7),
        due_date=date(2026, 2, 28),
        subtotal=304000,
        total_amount=334400,
        line_count=3,
    )
    values.update(changes)
    return Record(**values)


def test_reconcile_finds_every_kind_of_difference():
    report = reconcile(
        [_record("ACC-1"), _record("ACC-2", total_amount=1), _record("ACC-3", label="lost.pdf")],
        [_record("ACC-1"), _record("ACC-2"), _record("ACC-9")],
    )
    assert report.matches == ["ACC-1"]
    assert [(d.accounting_id, d.field, d.ours, d.theirs) for d in report.differences] == [
        ("ACC-2", "total_amount", 1, 334400)
    ]
    assert [r.accounting_id for r in report.only_ours] == ["ACC-3"]
    assert [r.accounting_id for r in report.only_theirs] == ["ACC-9"]
    assert not report.ok


def test_reconcile_all_matching():
    assert reconcile([_record()], [_record()]).ok


# --- reconcile: command, against the in-process accounting API ------------------------------


@pytest.fixture
def registered(samples_read):
    register_invoices(list(Invoice.objects.filter(status=Status.READY).order_by("id")), "clerk")
    return samples_read


@pytest.mark.django_db
def test_everything_matches_after_registering(registered):
    text = _run("reconcile")
    assert "Match: 8" in text
    assert "Everything registered here matches the accounting system." in text


@pytest.mark.django_db
def test_a_changed_value_is_reported(registered):
    invoice = Invoice.objects.get(original_filename="invoice_01.pdf")
    invoice.data = {**invoice.data, "total": 1}
    invoice.save(update_fields=["data"])
    out = io.StringIO()
    with pytest.raises(CommandError) as raised:
        call_command("reconcile", stdout=out)
    assert raised.value.returncode == 1
    assert (
        f"Different: invoice_01.pdf ({invoice.accounting_id}) total_amount: here 1"
        in out.getvalue()
    )


@pytest.mark.django_db
def test_registered_elsewhere_is_reported(registered, accounting_api_url):
    AccountingClient(accounting_api_url, MOCK_API_KEY).create_invoice(
        InvoicePayload(
            partner_code="P-1001",
            invoice_number="BY-HAND-1",
            issue_date=date(2026, 1, 10),
            due_date=date(2026, 2, 10),
            subtotal=1000,
            tax_amount=100,
            total_amount=1100,
            lines=(InvoiceLine("手入力", "式", 1000, "T10", quantity=1, unit_price=1000),),
        )
    )
    out = io.StringIO()
    with pytest.raises(CommandError):
        call_command("reconcile", stdout=out)
    assert (
        "In the accounting system but not registered here: ACC-0009 P-1001 BY-HAND-1"
        in out.getvalue()
    )


@pytest.mark.django_db
def test_missing_in_the_accounting_system_is_reported(registered):
    invoice = Invoice.objects.get(original_filename="invoice_02.pdf")
    invoice.accounting_id = "ACC-9999"
    invoice.save(update_fields=["accounting_id"])
    out = io.StringIO()
    with pytest.raises(CommandError):
        call_command("reconcile", stdout=out)
    text = out.getvalue()
    assert "Registered here but missing in the accounting system: invoice_02.pdf (ACC-9999" in text
    assert "In the accounting system but not registered here: ACC-0002" in text


@pytest.mark.django_db
def test_reconcile_never_writes(registered, accounting_api_url):
    client = AccountingClient(accounting_api_url, MOCK_API_KEY)
    before = client.list_invoices()
    _run("reconcile")
    assert client.list_invoices() == before


@pytest.mark.django_db
def test_unreachable_accounting_system(registered, settings):
    from conftest import free_port

    settings.ACCOUNTING_API_URL = f"http://127.0.0.1:{free_port()}"
    with pytest.raises(CommandError) as raised:
        call_command("reconcile", stdout=io.StringIO())
    assert raised.value.returncode == 2
