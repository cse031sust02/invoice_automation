"""SPEC-009b: the fix screen."""

import pytest
from django.urls import reverse

from apps.invoices.models import Correction, Invoice, RegistrationAttempt, Status
from integrations.accounting.client import get_client

pytestmark = pytest.mark.django_db


def _invoice(name: str) -> Invoice:
    return Invoice.objects.get(original_filename=name)


def _url(invoice: Invoice) -> str:
    return reverse("invoice-detail", args=[invoice.pk])


def _post_data(invoice: Invoice, action: str = "save", **changes) -> dict:
    """What the browser sends for the invoice as stored, with `changes` applied."""
    data = invoice.data
    post = {
        "action": action,
        "supplier_name": data.get("supplier_name") or "",
        "registration_no": data.get("registration_no") or "",
        "invoice_number": data.get("invoice_number") or "",
        "issue_date": data.get("issue_date") or "",
        "due_date": data.get("due_date") or "",
        "subtotal": data.get("subtotal") if data.get("subtotal") is not None else "",
        "tax_total": data.get("tax_total") if data.get("tax_total") is not None else "",
        "total": data.get("total") if data.get("total") is not None else "",
        "lines-TOTAL_FORMS": len(data["lines"]),
        "lines-INITIAL_FORMS": len(data["lines"]),
        "lines-MIN_NUM_FORMS": 1,
        "lines-MAX_NUM_FORMS": 1000,
    }
    for code, row in data.get("tax_breakdown", {}).items():
        post[f"{code.lower()}_taxable"] = row.get("taxable_amount") or ""
        post[f"{code.lower()}_tax"] = row.get("tax") or ""
    for i, line in enumerate(data["lines"]):
        for key, value in line.items():
            post[f"lines-{i}-{key}"] = "" if value is None else value
    post.update(changes)
    return post


# --- which page ------------------------------------------------------------------------


def test_needs_review_opens_the_fix_screen(clerk, samples_read):
    invoice = _invoice("invoice_08.jpg")
    response = clerk.get(_url(invoice))
    assert response.status_code == 200
    assert "invoices/fix.html" in [t.name for t in response.templates]
    html = response.content.decode()
    assert "Please confirm the handwritten change" in html
    assert "I checked the handwritten change against the original" in html
    assert "7 of 8 passed" in html
    assert 'value="2026-02-25"' in html  # the due date in a date picker


def test_ready_opens_the_fix_screen(clerk, samples_read):
    response = clerk.get(_url(_invoice("invoice_01.pdf")))
    assert "invoices/fix.html" in [t.name for t in response.templates]
    assert "8 of 8 passed" in response.content.decode()


def test_09_offers_the_calculated_total(clerk, samples_read):
    html = clerk.get(_url(_invoice("invoice_09.pdf"))).content.decode()
    assert "Use calculated total ¥147,496" in html
    assert "&quot;total&quot;: 147496" in html


@pytest.mark.parametrize("name", ["invoice_07.jpg", "invoice_10.jpg"])
def test_other_statuses_stay_read_only_and_refuse_posts(clerk, samples_read, name):
    invoice = _invoice(name)
    response = clerk.get(_url(invoice))
    assert "invoices/detail.html" in [t.name for t in response.templates]

    before = invoice.data
    response = clerk.post(_url(invoice), _post_data(invoice, total=1))
    assert response.status_code == 302
    invoice.refresh_from_db()
    assert invoice.data == before
    assert invoice.status == Status.CANNOT_REGISTER
    assert not Correction.objects.exists()

    response = clerk.post(reverse("invoice-reject", args=[invoice.pk]), {"reason": "x"})
    invoice.refresh_from_db()
    assert invoice.status == Status.CANNOT_REGISTER


def test_login_required(client, samples_read):
    invoice = _invoice("invoice_09.pdf")
    response = client.post(_url(invoice), _post_data(invoice, total=147496))
    assert response.status_code == 302 and "/login/" in response["Location"]
    assert not Correction.objects.exists()


# --- invalid input -----------------------------------------------------------------------


@pytest.mark.parametrize(
    "changes, field",
    [
        ({"due_date": "2026-02-31"}, "due_date"),
        ({"total": "147496.5"}, "total"),
        ({"lines-0-amount": ""}, "amount"),
        ({"lines-0-amount": "12.5"}, "amount"),
        ({"lines-0-tax_code": "T05"}, "tax_code"),
        ({"lines-0-quantity": "-1"}, "quantity"),
        ({"registration_no": "4040004000404"}, "registration_no"),
    ],
)
def test_invalid_input_is_refused_and_nothing_changes(clerk, samples_read, changes, field):
    invoice = _invoice("invoice_09.pdf")
    before = invoice.data
    response = clerk.post(_url(invoice), _post_data(invoice, **changes))
    assert response.status_code == 400
    assert "Nothing was saved" in response.content.decode()
    form, formset = response.context["form"], response.context["formset"]
    errors = {**form.errors, **formset.forms[0].errors}
    assert field in errors
    invoice.refresh_from_db()
    assert invoice.data == before
    assert not Correction.objects.exists()


def test_no_lines_is_refused(clerk, samples_read):
    invoice = _invoice("invoice_09.pdf")
    post = _post_data(invoice, **{"lines-0-DELETE": "on", "lines-1-DELETE": "on"})
    response = clerk.post(_url(invoice), post)
    assert response.status_code == 400
    assert response.context["formset"].non_form_errors()
    assert not Correction.objects.exists()


def test_commas_and_yen_signs_are_accepted(clerk, samples_read):
    invoice = _invoice("invoice_09.pdf")
    clerk.post(_url(invoice), _post_data(invoice, total="¥147,496"))
    invoice.refresh_from_db()
    assert invoice.data["total"] == 147496
    assert invoice.status == Status.READY


# --- saving ------------------------------------------------------------------------------


def test_save_records_corrections_with_the_clerk_and_rechecks(clerk, samples_read):
    invoice = _invoice("invoice_09.pdf")
    response = clerk.post(_url(invoice), _post_data(invoice, total="147496"))
    assert response.status_code == 302 and response["Location"] == _url(invoice)
    correction = Correction.objects.get()
    assert (correction.field, correction.old_value, correction.new_value, correction.actor) == (
        "total",
        "147497",
        "147496",
        "clerk",
    )
    invoice.refresh_from_db()
    assert invoice.status == Status.READY
    assert not RegistrationAttempt.objects.exists()  # saving never sends


def test_removing_and_adding_lines(clerk, samples_read):
    invoice = _invoice("invoice_09.pdf")
    post = _post_data(
        invoice,
        **{
            "lines-TOTAL_FORMS": 3,
            "lines-2-description": "送料",
            "lines-2-amount": "1000",
            "lines-2-tax_code": "T10",
        },
    )
    clerk.post(_url(invoice), post)
    invoice.refresh_from_db()
    assert len(invoice.data["lines"]) == 3
    assert invoice.data["lines"][2]["unit"] == ""
    assert Correction.objects.get().field == "lines[2]"


def test_a_blank_added_line_is_ignored(clerk, samples_read):
    invoice = _invoice("invoice_09.pdf")
    clerk.post(_url(invoice), _post_data(invoice, **{"lines-TOTAL_FORMS": 3}))
    invoice.refresh_from_db()
    assert len(invoice.data["lines"]) == 2
    assert not Correction.objects.exists()


# --- approve ----------------------------------------------------------------------------


def test_08_with_date_and_tick_is_registered_and_moves_to_the_next(clerk, samples_read):
    invoice = _invoice("invoice_08.jpg")
    post = _post_data(invoice, "approve", due_date="2026-03-15", handwriting_checked="on")
    response = clerk.post(_url(invoice), post)

    invoice.refresh_from_db()
    assert invoice.status == Status.REGISTERED
    registered = next(r for r in get_client().list_invoices() if r.invoice_number == "TF-2026-0125")
    assert registered.due_date.isoformat() == "2026-03-15"
    # Next Needs review invoice: 09.
    assert response["Location"] == _url(_invoice("invoice_09.pdf"))
    history = invoice.history.order_by("id")
    assert all(h.actor == "clerk" for h in history if h.to_status == Status.REGISTERED)


def test_08_without_the_tick_is_not_sent(clerk, samples_read):
    invoice = _invoice("invoice_08.jpg")
    response = clerk.post(_url(invoice), _post_data(invoice, "approve", due_date="2026-03-15"))
    assert response["Location"] == _url(invoice)
    invoice.refresh_from_db()
    assert invoice.status == Status.NEEDS_REVIEW
    assert not RegistrationAttempt.objects.exists()
    page = clerk.get(_url(invoice)).content.decode()
    assert "Saved, but not sent" in page


def test_09_with_the_printed_total_is_not_sent(clerk, samples_read):
    invoice = _invoice("invoice_09.pdf")
    clerk.post(_url(invoice), _post_data(invoice, "approve"))
    invoice.refresh_from_db()
    assert invoice.status == Status.NEEDS_REVIEW
    assert not RegistrationAttempt.objects.exists()


def test_09_with_the_calculated_total_is_registered(clerk, samples_read):
    invoice = _invoice("invoice_09.pdf")
    response = clerk.post(_url(invoice), _post_data(invoice, "approve", total="147496"))
    invoice.refresh_from_db()
    assert invoice.status == Status.REGISTERED
    registered = next(r for r in get_client().list_invoices() if r.invoice_number == "OSK-26-0128")
    assert registered.total_amount == 147496
    assert Correction.objects.get().field == "total"
    # 08 is the only one left in review.
    assert response["Location"] == _url(_invoice("invoice_08.jpg"))


def test_last_one_goes_back_to_the_list(clerk, samples_read):
    _invoice("invoice_08.jpg").delete()
    invoice = _invoice("invoice_09.pdf")
    response = clerk.post(_url(invoice), _post_data(invoice, "approve", total="147496"))
    assert response["Location"] == reverse("invoice-list")


def test_supplier_choice_on_the_screen(clerk, samples_read):
    invoice = _invoice("invoice_09.pdf")
    conflict = _post_data(invoice, total="147496", registration_no="T3030003000303")
    clerk.post(_url(invoice), conflict)
    html = clerk.get(_url(invoice)).content.decode()
    assert "Choose the supplier" in html and 'value="P-1004"' in html

    clerk.post(_url(invoice), {**conflict, "action": "approve", "supplier_code": "P-1004"})
    invoice.refresh_from_db()
    assert invoice.status == Status.REGISTERED
    assert invoice.partner_code == "P-1004"
    assert invoice.checks.get(number=7).message.startswith("Chosen by clerk:")


# --- reject -------------------------------------------------------------------------------


def test_reject_needs_a_reason(clerk, samples_read):
    invoice = _invoice("invoice_09.pdf")
    response = clerk.post(reverse("invoice-reject", args=[invoice.pk]), {"reason": " "})
    assert response["Location"] == _url(invoice)
    invoice.refresh_from_db()
    assert invoice.status == Status.NEEDS_REVIEW


def test_reject_is_final_and_moves_to_the_next(clerk, samples_read):
    invoice = _invoice("invoice_09.pdf")
    response = clerk.post(
        reverse("invoice-reject", args=[invoice.pk]), {"reason": "Wrong total, asked for a new one"}
    )
    assert response["Location"] == _url(_invoice("invoice_08.jpg"))
    invoice.refresh_from_db()
    assert invoice.status == Status.REJECTED
    assert invoice.history.first().reason == "Rejected by clerk: Wrong total, asked for a new one"

    page = clerk.get(_url(invoice))
    assert "invoices/detail.html" in [t.name for t in page.templates]
    clerk.post(_url(invoice), _post_data(invoice, "approve", total="147496"))
    invoice.refresh_from_db()
    assert invoice.status == Status.REJECTED


def test_reject_requires_post(clerk, samples_read):
    invoice = _invoice("invoice_09.pdf")
    assert clerk.get(reverse("invoice-reject", args=[invoice.pk])).status_code == 405


# --- accounting system down ----------------------------------------------------------


def test_checks_unavailable_saves_nothing(clerk, samples_read, monkeypatch):
    from apps.invoices.services import checking

    def down(client):
        raise checking.AccountingUnavailableForChecks("down")

    invoice = _invoice("invoice_09.pdf")
    monkeypatch.setattr(checking, "load_reference_data", down)
    response = clerk.post(_url(invoice), _post_data(invoice, total="147496"))
    assert response.status_code == 503
    assert "Nothing was saved" in response.content.decode()
    invoice.refresh_from_db()
    assert invoice.data["total"] == 147497
    assert not Correction.objects.exists()


def test_tax_code_message_reads_well(clerk, samples_read):
    invoice = _invoice("invoice_09.pdf")
    response = clerk.post(_url(invoice), _post_data(invoice, **{"lines-0-tax_code": "T05"}))
    assert "Choose 10% or 8%." in response.content.decode()


def test_summary_says_what_to_fix_and_what_passed(clerk, samples_read):
    html = clerk.get(_url(_invoice("invoice_09.pdf"))).content.decode()
    assert "1 thing to fix before this can be registered" in html
    assert 'href="#card-5"' in html
    assert "How to fix" in html and "On the invoice" in html
    assert "+¥1" in html  # printed total is ¥1 more than calculated
    assert "Not passed" in html and "✓ Passed (7)" in html


def test_ready_summary(clerk, samples_read):
    html = clerk.get(_url(_invoice("invoice_01.pdf"))).content.decode()
    assert "Ready to register: all 8 checks passed" in html
    assert "Not passed" not in html


def test_answered_question_shows_as_answered(clerk, samples_read):
    invoice = _invoice("invoice_08.jpg")
    clerk.post(_url(invoice), _post_data(invoice, handwriting_checked="on"))
    html = clerk.get(_url(invoice)).content.decode()
    assert "Ready to register" in html
    assert ">Answered<" in html
