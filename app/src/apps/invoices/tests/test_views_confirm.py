"""TASK-008c: confirm and register."""

import pytest
from django.test import Client
from django.urls import reverse

from apps.invoices.models import Invoice, Status
from apps.invoices.services.intake import create_batch
from conftest import MOCK_API_KEY
from integrations.accounting import AccountingClient

from .conftest import SAMPLES_DIR

pytestmark = pytest.mark.django_db


def test_confirm_groups_the_samples(clerk, samples_read):
    response = clerk.get(reverse("batch-confirm", args=[samples_read.pk]))
    ctx = response.context
    assert (len(ctx["ready"]), len(ctx["review"]), len(ctx["blocked"])) == (8, 2, 2)
    html = response.content.decode()
    assert html.count('name="invoice"') == 8
    assert html.count("checked") == 8
    assert "Register 8 invoices · ¥3,519,715" in html
    assert "12 invoices read — please confirm" in html
    assert html.count('class="pv"') == 12  # every file name previews on hover


def test_register_only_the_ticked_ones(clerk, samples_read, screens):
    ready = list(Invoice.objects.filter(status=Status.READY).order_by("id"))
    held_back = ready[-1]
    ticked = [str(i.pk) for i in ready[:-1]]

    response = clerk.post(reverse("batch-register", args=[samples_read.pk]), {"invoice": ticked})
    assert response.status_code == 302
    assert response.url.endswith("?done=1")

    registered = Invoice.objects.filter(status=Status.REGISTERED)
    assert {str(i.pk) for i in registered} == set(ticked)
    held_back.refresh_from_db()
    assert held_back.status == Status.READY
    for invoice in registered:
        assert invoice.history.get(to_status=Status.REGISTERED).actor == "clerk"
    in_api = AccountingClient(screens.ACCOUNTING_API_URL, MOCK_API_KEY).list_invoices()
    assert len(in_api) == 7

    result = clerk.get(response.url)
    html = result.content.decode()
    assert "7 invoices registered" in html
    assert "ACC-0001" in html
    assert "2 invoices still need your fix" in html


def test_foreign_and_non_ready_ids_are_ignored(clerk, samples_read, screens):
    other = create_batch([("invoice_11.jpg", (SAMPLES_DIR / "invoice_11.jpg").read_bytes())])
    from apps.invoices.services.reading import read_invoice

    foreign = other.invoices.get()
    read_invoice(foreign)
    needs_review = Invoice.objects.get(original_filename="invoice_09.pdf")

    clerk.post(
        reverse("batch-register", args=[samples_read.pk]),
        {"invoice": [str(foreign.pk), str(needs_review.pk), "abc"]},
    )
    assert not Invoice.objects.filter(status=Status.REGISTERED).exists()


def test_register_without_csrf_is_refused(user, samples_read):
    browser = Client(enforce_csrf_checks=True)
    browser.force_login(user)
    ready = Invoice.objects.filter(status=Status.READY).first()
    response = browser.post(
        reverse("batch-register", args=[samples_read.pk]), {"invoice": [str(ready.pk)]}
    )
    assert response.status_code == 403
    assert not Invoice.objects.filter(status=Status.REGISTERED).exists()


def test_register_with_nothing_ticked(clerk, samples_read):
    response = clerk.post(reverse("batch-register", args=[samples_read.pk]), {})
    assert response.status_code == 302
    assert not Invoice.objects.filter(status=Status.REGISTERED).exists()


def test_register_needs_post(clerk, samples_read):
    assert clerk.get(reverse("batch-register", args=[samples_read.pk])).status_code == 405
