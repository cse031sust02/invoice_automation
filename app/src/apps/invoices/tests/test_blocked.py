"""SPEC-010a: the Can't register screen and its actions."""

import pytest
from django.urls import reverse

from apps.invoices.models import Invoice, RegistrationAttempt, Status
from apps.invoices.services.registration import register_invoices
from apps.invoices.services.status import set_status
from integrations.accounting import AccountingClient, Partner

pytestmark = pytest.mark.django_db

NEW_SUPPLIER = Partner("P-1099", "新星ロジスティクス株式会社", (), "T9090009000909")


def _invoice(name: str) -> Invoice:
    return Invoice.objects.get(original_filename=name)


def _url(invoice: Invoice, name: str = "invoice-detail") -> str:
    return reverse(name, args=[invoice.pk])


def _templates(response) -> list[str]:
    return [t.name for t in response.templates]


@pytest.fixture
def supplier_added(monkeypatch):
    """The accounting system's partner list after someone added 新星ロジスティクス."""
    original = AccountingClient.list_partners
    monkeypatch.setattr(
        AccountingClient, "list_partners", lambda self: [*original(self), NEW_SUPPLIER]
    )


# --- duplicate (07) ------------------------------------------------------------------------


def test_07_shows_both_copies_side_by_side(clerk, samples_read):
    invoice, first = _invoice("invoice_07.jpg"), _invoice("invoice_01.pdf")
    response = clerk.get(_url(invoice))
    assert "invoices/blocked.html" in _templates(response)
    html = response.content.decode()
    assert "This invoice was already uploaded" in html
    assert "invoice_07.jpg is a second copy of YM-2026-0107" in html
    assert "This upload" in html and "Uploaded earlier" in html
    assert f'href="{_url(first)}"' in html
    assert "Discard duplicate" in html and "It’s a different invoice" in html


def test_07_after_01_is_registered_shows_the_accounting_id(clerk, samples_read):
    first = _invoice("invoice_01.pdf")
    register_invoices([first], actor="clerk")
    invoice = _invoice("invoice_07.jpg")
    clerk.post(_url(invoice, "invoice-check-again"))
    invoice.refresh_from_db()
    assert invoice.status == Status.CANNOT_REGISTER
    html = clerk.get(_url(invoice)).content.decode()
    assert "This invoice is already registered" in html
    assert "Already registered (ACC-0001)" in html
    assert f'href="{_url(first)}"' in html


def test_duplicate_only_in_the_accounting_system_is_fetched_from_it(clerk, samples_read):
    register_invoices([_invoice("invoice_01.pdf")], actor="clerk")
    _invoice("invoice_01.pdf").delete()  # registered outside this app, as far as we know
    invoice = _invoice("invoice_07.jpg")
    clerk.post(_url(invoice, "invoice-check-again"))
    html = clerk.get(_url(invoice)).content.decode()
    assert "Already registered (ACC-0001)" in html
    assert "Accounting system" in html
    assert "¥334,400" in html


def test_discard_duplicate(clerk, samples_read):
    invoice = _invoice("invoice_07.jpg")
    response = clerk.post(_url(invoice, "invoice-discard"))
    invoice.refresh_from_db()
    assert invoice.status == Status.REJECTED
    reason = invoice.history.first().reason
    assert reason.startswith("Duplicate of YM-2026-0107 (invoice_01.pdf, uploaded earlier)")
    assert reason.endswith("discarded by clerk.")
    assert not RegistrationAttempt.objects.exists()
    # Next Can't register invoice: 10.
    assert response["Location"] == _url(_invoice("invoice_10.jpg"))


@pytest.mark.parametrize("name", ["invoice_10.jpg", "invoice_01.pdf"])
def test_discard_only_for_duplicates(clerk, samples_read, name):
    invoice = _invoice(name)
    before = invoice.status
    clerk.post(_url(invoice, "invoice-discard"))
    invoice.refresh_from_db()
    assert invoice.status == before


def test_its_a_different_invoice_opens_the_fix_screen_and_checks_still_decide(clerk, samples_read):
    invoice = _invoice("invoice_07.jpg")
    response = clerk.post(_url(invoice, "invoice-correct"))
    assert response["Location"] == _url(invoice)
    invoice.refresh_from_db()
    assert invoice.status == Status.NEEDS_REVIEW
    assert invoice.history.first().reason == "clerk: not a duplicate, correcting the values."

    page = clerk.get(_url(invoice))
    assert "invoices/fix.html" in _templates(page)
    assert "This may be a duplicate" in page.content.decode()

    # Saved unchanged: still the same invoice, so check 8 sends it back.
    from apps.invoices.tests.test_views_fix import _post_data

    clerk.post(_url(invoice), _post_data(invoice))
    invoice.refresh_from_db()
    assert invoice.status == Status.CANNOT_REGISTER

    # Corrected number: no longer a duplicate.
    clerk.post(_url(invoice, "invoice-correct"))
    invoice.refresh_from_db()
    clerk.post(_url(invoice), _post_data(invoice, invoice_number="YM-2026-0170"))
    invoice.refresh_from_db()
    assert invoice.status == Status.READY


# --- supplier not found (10) ---------------------------------------------------------------


def test_10_explains_the_missing_supplier(clerk, samples_read):
    html = clerk.get(_url(_invoice("invoice_10.jpg"))).content.decode()
    assert "Supplier not found" in html
    assert "新星ロジスティクス株式会社 (registration number T9090009000909)" in html
    assert "Check again" in html and "Correct the values" in html


def test_check_again_while_the_supplier_is_missing(clerk, samples_read):
    invoice = _invoice("invoice_10.jpg")
    response = clerk.post(_url(invoice, "invoice-check-again"))
    invoice.refresh_from_db()
    assert invoice.status == Status.CANNOT_REGISTER
    page = clerk.get(response["Location"]).content.decode()
    assert "Checked again: still can’t register" in page
    assert invoice.history.first().actor != "clerk"  # unchanged status: no new entry


def test_check_again_after_the_supplier_is_added(clerk, samples_read, supplier_added):
    invoice = _invoice("invoice_10.jpg")
    response = clerk.post(_url(invoice, "invoice-check-again"))
    invoice.refresh_from_db()
    assert invoice.status == Status.READY
    assert invoice.partner_code == "P-1099"
    change = invoice.history.first()
    assert (change.actor, change.to_status) == ("clerk", Status.READY)
    assert "Ready to register" in clerk.get(response["Location"]).content.decode()


def test_refused_by_the_accounting_system_shows_the_error(clerk, samples_read, supplier_added):
    invoice = _invoice("invoice_10.jpg")
    clerk.post(_url(invoice, "invoice-check-again"))
    # The app believes the supplier exists, the real accounting system does not.
    register_invoices([_invoice("invoice_10.jpg")], actor="clerk")
    invoice.refresh_from_db()
    assert invoice.status == Status.CANNOT_REGISTER
    html = clerk.get(_url(invoice)).content.decode()
    assert "The accounting system refused it" in html
    assert "PARTNER_NOT_FOUND" in html
    assert "Values sent" in html


def test_refused_needs_review_shows_a_card_on_the_fix_screen(clerk, samples_read):
    invoice = _invoice("invoice_01.pdf")
    RegistrationAttempt.objects.create(
        invoice=invoice,
        actor="clerk",
        payload={},
        result=RegistrationAttempt.Result.REJECTED,
        error_code="VALIDATION_ERROR",
        error_message="due_date must be on or after issue_date",
    )
    set_status(invoice, Status.NEEDS_REVIEW, actor="clerk", reason="refused")
    html = clerk.get(_url(invoice)).content.decode()
    assert "The accounting system refused it" in html
    assert "VALIDATION_ERROR: due_date must be on or after issue_date" in html


# --- shared -------------------------------------------------------------------------------


def test_other_blocked_invoices_are_listed(clerk, samples_read):
    html = clerk.get(_url(_invoice("invoice_07.jpg"))).content.decode()
    assert "Also can’t register" in html
    assert f'href="{_url(_invoice("invoice_10.jpg"))}"' in html


def test_reject_from_the_blocked_screen(clerk, samples_read):
    invoice = _invoice("invoice_10.jpg")
    response = clerk.post(_url(invoice, "invoice-reject"), {"reason": "Not our supplier"})
    invoice.refresh_from_db()
    assert invoice.status == Status.REJECTED
    assert invoice.history.first().reason == "Rejected by clerk: Not our supplier"
    assert response["Location"] == _url(_invoice("invoice_07.jpg"))


@pytest.mark.parametrize("action", ["invoice-check-again", "invoice-correct"])
@pytest.mark.parametrize("name", ["invoice_01.pdf", "invoice_09.pdf"])
def test_actions_refused_for_other_statuses(clerk, samples_read, action, name):
    invoice = _invoice(name)
    before = invoice.status
    response = clerk.post(_url(invoice, action))
    assert response["Location"] == _url(invoice)
    invoice.refresh_from_db()
    assert invoice.status == before
    assert "not Can’t register" in clerk.get(_url(invoice)).content.decode()


@pytest.mark.parametrize("action", ["invoice-check-again", "invoice-correct", "invoice-discard"])
def test_actions_need_post_and_login(client, clerk, samples_read, action):
    invoice = _invoice("invoice_07.jpg")
    assert clerk.get(_url(invoice, action)).status_code == 405
    clerk.logout()
    response = client.post(_url(invoice, action))
    assert response.status_code == 302 and "/login/" in response["Location"]
    invoice.refresh_from_db()
    assert invoice.status == Status.CANNOT_REGISTER
