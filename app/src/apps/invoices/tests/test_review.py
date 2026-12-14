"""SPEC-009: corrections, human decisions, approve and reject."""

import copy
from datetime import date

import pytest

from apps.invoices.models import Correction, Invoice, Status
from apps.invoices.services.review import NotEditable, approve, reject, save_corrections
from integrations.accounting.client import get_client

pytestmark = pytest.mark.django_db

ACTOR = "clerk"


def _invoice(name: str) -> Invoice:
    return Invoice.objects.get(original_filename=name)


def _values(invoice: Invoice, **changes) -> dict:
    values = copy.deepcopy(invoice.data)
    values.update(changes)
    return values


def _check(invoice: Invoice, number: int):
    return invoice.checks.get(number=number)


def _registered(invoice_number: str):
    return next(r for r in get_client().list_invoices() if r.invoice_number == invoice_number)


# --- corrections -------------------------------------------------------------------------


def test_one_correction_per_changed_field_and_extraction_untouched(samples_read):
    invoice = _invoice("invoice_08.jpg")
    extraction_before = list(invoice.extractions.values_list("raw", flat=True))
    values = _values(invoice, due_date=date(2026, 3, 15))
    values["lines"][1]["quantity"] = 1

    save_corrections(invoice, values, ACTOR)

    changes = {c.field: (c.old_value, c.new_value, c.actor) for c in Correction.objects.all()}
    assert changes == {
        "due_date": ("2026-02-25", "2026-03-15", ACTOR),
        "lines[1].quantity": ("", "1", ACTOR),
    }
    invoice.refresh_from_db()
    assert invoice.data["due_date"] == "2026-03-15"
    assert invoice.data["handwritten_marks"]  # kept
    assert list(invoice.extractions.values_list("raw", flat=True)) == extraction_before


def test_saving_unchanged_values_records_nothing(samples_read):
    invoice = _invoice("invoice_01.pdf")
    status = save_corrections(invoice, _values(invoice), ACTOR)
    assert status == Status.READY
    assert not Correction.objects.exists()


def test_checks_rerun_after_saving(samples_read):
    invoice = _invoice("invoice_01.pdf")
    status = save_corrections(invoice, _values(invoice, total=invoice.data["total"] + 1), ACTOR)
    assert status == Status.NEEDS_REVIEW
    assert not _check(invoice, 5).passed


def test_added_and_removed_lines_are_recorded(samples_read):
    invoice = _invoice("invoice_09.pdf")
    values = _values(invoice)
    removed = values["lines"].pop()
    save_corrections(invoice, values, ACTOR)
    correction = Correction.objects.get()
    assert correction.field == "lines[1]"
    assert removed["description"] in correction.old_value
    assert correction.new_value == ""


# --- invoice 08: handwritten due date --------------------------------------------------


def test_08_without_handwriting_review_stays_in_review_and_is_not_sent(samples_read):
    invoice = _invoice("invoice_08.jpg")
    result = approve(invoice, _values(invoice, due_date=date(2026, 3, 15)), ACTOR)
    assert result is None
    invoice.refresh_from_db()
    assert invoice.status == Status.NEEDS_REVIEW
    assert not invoice.attempts.exists()


def test_08_with_date_and_handwriting_review_registers(samples_read):
    invoice = _invoice("invoice_08.jpg")
    values = _values(invoice, due_date=date(2026, 3, 15))

    result = approve(invoice, values, ACTOR, handwriting_checked=True)

    assert result.sent and result.status == Status.REGISTERED
    assert "checked against the original by clerk" in _check(invoice, 6).message
    assert _registered("TF-2026-0125").due_date == date(2026, 3, 15)


def test_handwriting_review_is_cleared_when_unticked(samples_read):
    invoice = _invoice("invoice_08.jpg")
    assert save_corrections(invoice, _values(invoice), ACTOR, handwriting_checked=True) == (
        Status.READY
    )
    assert save_corrections(invoice, _values(invoice), ACTOR) == Status.NEEDS_REVIEW
    invoice.refresh_from_db()
    assert "handwriting_checked_by" not in invoice.reviews


# --- invoice 09: printed total off by ¥1 -----------------------------------------------


def test_09_with_printed_total_cannot_be_approved(samples_read):
    invoice = _invoice("invoice_09.pdf")
    assert approve(invoice, _values(invoice), ACTOR, handwriting_checked=True) is None
    invoice.refresh_from_db()
    assert invoice.status == Status.NEEDS_REVIEW
    assert not invoice.attempts.exists()


def test_09_with_calculated_total_registers(samples_read):
    invoice = _invoice("invoice_09.pdf")
    result = approve(invoice, _values(invoice, total=147496), ACTOR)
    assert result.status == Status.REGISTERED
    assert _registered("OSK-26-0128").total_amount == 147496
    assert Correction.objects.get().field == "total"


# --- supplier choice ---------------------------------------------------------------------


def test_supplier_choice_resolves_a_conflict_and_names_the_person(samples_read):
    invoice = _invoice("invoice_09.pdf")
    # Another partner's registration number next to this supplier's printed name.
    values = _values(invoice, total=147496, registration_no="T3030003000303")
    assert save_corrections(invoice, values, ACTOR) == Status.NEEDS_REVIEW
    assert "Choose the right supplier" in _check(invoice, 7).message

    assert save_corrections(invoice, values, ACTOR, supplier_code="P-1004") == Status.READY
    invoice.refresh_from_db()
    assert invoice.partner_code == "P-1004"
    assert _check(invoice, 7).message.startswith("Chosen by clerk:")
    assert invoice.reviews["supplier_chosen"] == {"code": "P-1004", "by": ACTOR}


def test_unknown_supplier_code_is_ignored(samples_read):
    invoice = _invoice("invoice_09.pdf")
    values = _values(invoice, total=147496, registration_no="T3030003000303")
    assert save_corrections(invoice, values, ACTOR, supplier_code="P-9999") == (Status.NEEDS_REVIEW)


def test_reviews_never_skip_arithmetic(samples_read):
    invoice = _invoice("invoice_08.jpg")
    values = _values(invoice, total=1)
    assert save_corrections(invoice, values, ACTOR, True, "P-1003") == Status.NEEDS_REVIEW
    assert not _check(invoice, 5).passed


# --- duplicates ----------------------------------------------------------------------------


def test_changing_the_number_to_a_registered_one_cannot_be_registered(samples_read):
    first = _invoice("invoice_08.jpg")
    approve(first, _values(first), ACTOR, handwriting_checked=True)
    second = _invoice("invoice_11.jpg")
    # Same supplier and number as the invoice just registered.
    values = _values(
        second,
        supplier_name=first.data["supplier_name"],
        registration_no=first.data["registration_no"],
        invoice_number=first.data["invoice_number"],
    )
    assert save_corrections(second, values, ACTOR) == Status.CANNOT_REGISTER


# --- reject and editability ------------------------------------------------------------


def test_reject_needs_a_reason(samples_read):
    invoice = _invoice("invoice_09.pdf")
    with pytest.raises(ValueError):
        reject(invoice, ACTOR, "  ")
    invoice.refresh_from_db()
    assert invoice.status == Status.NEEDS_REVIEW


def test_reject_is_final(samples_read):
    invoice = _invoice("invoice_09.pdf")
    reject(invoice, ACTOR, "Supplier will send a corrected invoice.")
    invoice.refresh_from_db()
    assert invoice.status == Status.REJECTED
    assert invoice.history.first().reason == (
        "Rejected by clerk: Supplier will send a corrected invoice."
    )
    with pytest.raises(NotEditable):
        save_corrections(invoice, _values(invoice, total=147496), ACTOR)
    with pytest.raises(NotEditable):
        reject(invoice, ACTOR, "again")


@pytest.mark.parametrize("name", ["invoice_07.jpg", "invoice_10.jpg"])
def test_cannot_register_invoices_are_not_editable_but_can_be_rejected(samples_read, name):
    invoice = _invoice(name)
    with pytest.raises(NotEditable):
        save_corrections(invoice, _values(invoice), ACTOR)
    reject(invoice, ACTOR, "Sent to us by mistake")  # SPEC-010
    invoice.refresh_from_db()
    assert invoice.status == Status.REJECTED


def test_registered_invoices_are_not_editable(samples_read):
    invoice = _invoice("invoice_01.pdf")
    approve(invoice, _values(invoice), ACTOR)
    invoice.refresh_from_db()
    assert invoice.status == Status.REGISTERED
    with pytest.raises(NotEditable):
        save_corrections(invoice, _values(invoice), ACTOR)


def test_nothing_is_saved_when_the_checks_cannot_run(samples_read, monkeypatch):
    from apps.invoices.services import checking

    def down(client):
        raise checking.AccountingUnavailableForChecks("accounting system down")

    invoice = _invoice("invoice_09.pdf")
    monkeypatch.setattr(checking, "load_reference_data", down)
    with pytest.raises(checking.AccountingUnavailableForChecks):
        save_corrections(invoice, _values(invoice, total=147496), ACTOR)
    invoice.refresh_from_db()
    assert invoice.data["total"] == 147497
    assert invoice.status == Status.NEEDS_REVIEW
    assert not Correction.objects.exists()
