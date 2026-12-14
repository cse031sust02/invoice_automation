"""SPEC-010b: the activity log, each invoice's timeline, and corrected values on show."""

import copy
from datetime import date

import pytest
from django.urls import reverse

from apps.invoices import views
from apps.invoices.models import Decision, Invoice, RegistrationAttempt, Status
from apps.invoices.services.intake import create_batch
from apps.invoices.services.registration import register_invoices
from apps.invoices.services.review import approve, reject, save_corrections

pytestmark = pytest.mark.django_db

LOG = reverse("registration-log")


def _invoice(name: str) -> Invoice:
    return Invoice.objects.get(original_filename=name)


def _values(invoice: Invoice, **changes) -> dict:
    values = copy.deepcopy(invoice.data)
    values.update(changes)
    return values


def _page(client, invoice: Invoice) -> str:
    return client.get(reverse("invoice-detail", args=[invoice.pk])).content.decode()


def _titles(client, invoice: Invoice) -> list[str]:
    response = client.get(reverse("invoice-detail", args=[invoice.pk]))
    return [e.title for e in response.context["timeline"]]


@pytest.fixture
def story(samples_read):
    """A day's work: 8 registered, 09 and 08 fixed and registered, 07 rejected, 10 blocked."""
    register_invoices(list(Invoice.objects.filter(status=Status.READY).order_by("id")), "clerk")
    nine = _invoice("invoice_09.pdf")
    approve(nine, _values(nine, total=147496), "clerk")
    eight = _invoice("invoice_08.jpg")
    approve(eight, _values(eight, due_date=date(2026, 3, 15)), "clerk", handwriting_checked=True)
    reject(_invoice("invoice_07.jpg"), "clerk", "Second copy of YM-2026-0107")
    return samples_read


# --- the activity log ---------------------------------------------------------------------


def test_log_tells_what_happened_newest_first(clerk, story):
    response = clerk.get(LOG)
    assert response.status_code == 200
    events = response.context["events"]
    times = [e.time for e in events]
    assert times == sorted(times, reverse=True)
    assert events[0].title == "Rejected"  # the last thing done
    titles = [e.title for e in events]
    assert "Corrected Total" in titles
    assert "Confirmed the handwritten change" in titles
    assert "Checked: can’t register" in titles
    html = response.content.decode()
    assert "Activity log" in html
    assert "¥147,497 → ¥147,496" in html
    assert "shows where each invoice is <em>now</em>" in html


def test_log_leaves_out_internal_steps(clerk, story):
    titles = {e.title for e in clerk.get(LOG).context["events"]}
    assert not any(t.startswith(("Reading", "Registering")) for t in titles)
    # A successful send shows once, as "Registered as …", not twice.
    assert "Sent to the accounting system" not in titles


def test_log_names_who_did_it(clerk, story):
    events = clerk.get(LOG).context["events"]
    corrected = next(e for e in events if e.title == "Corrected Total")
    assert corrected.actor == "clerk"
    assert corrected.invoice.original_filename == "invoice_09.pdf"
    blocked = next(e for e in events if e.title == "Checked: can’t register")
    assert blocked.actor == "system"


@pytest.mark.parametrize(
    "kind, expected",
    [
        (None, None),
        ("registered", 10),
        ("person", 3),  # 09 total, 08 due date, 08 handwriting confirmed
        ("problem", 4),  # 07, 08, 09, 10 when first checked
        ("rejected", 1),
    ],
)
def test_log_filters(clerk, story, kind, expected):
    response = clerk.get(LOG, {"kind": kind} if kind else {})
    tabs = {value: n for value, _label, n in response.context["tabs"]}
    assert len(response.context["events"]) == tabs[kind]
    if expected is not None:
        assert tabs[kind] == expected


def test_unknown_filter_shows_everything(clerk, story):
    everything = clerk.get(LOG).context["events"]
    assert len(clerk.get(LOG, {"kind": "nonsense"}).context["events"]) == len(everything)


@pytest.mark.parametrize("query", ["OSK-26-0128", "invoice_09", "ACC-0009"])
def test_log_search(clerk, story, query):
    events = clerk.get(LOG, {"q": query}).context["events"]
    assert events
    assert {e.invoice.original_filename for e in events} == {"invoice_09.pdf"}


def test_log_search_with_no_match(clerk, story):
    response = clerk.get(LOG, {"q": "nothing-like-this"})
    assert response.context["events"] == []
    assert "Nothing matches" in response.content.decode()


def test_log_pages(clerk, story, monkeypatch):
    monkeypatch.setattr(views, "LOG_PAGE_SIZE", 5)
    first = clerk.get(LOG, {"kind": "registered"})
    assert len(first.context["events"]) == 5
    assert "Page 1 of 2" in first.content.decode()
    second = clerk.get(LOG, {"kind": "registered", "page": 2})
    assert len(second.context["events"]) == 5
    assert "kind=registered&amp;page=1" in second.content.decode()
    assert {e.invoice.pk for e in first.context["events"]}.isdisjoint(
        {e.invoice.pk for e in second.context["events"]}
    )
    assert clerk.get(LOG, {"page": "x"}).context["page"].number == 1
    last = clerk.get(LOG).context["page"].num_pages
    assert clerk.get(LOG, {"page": 999}).context["page"].number == last


def test_empty_log(clerk, screens):
    create_batch([("waiting.pdf", b"%PDF-1.4 test")])
    response = clerk.get(LOG)
    assert response.context["events"] == []
    assert "Nothing has happened yet" in response.content.decode()


def test_log_requires_login(client, story):
    response = client.get(LOG)
    assert response.status_code == 302 and "/login/" in response["Location"]


# --- one invoice's story --------------------------------------------------------------------


def test_09_tells_the_whole_story_in_order(clerk, story):
    nine = _invoice("invoice_09.pdf")
    assert _titles(clerk, nine) == [
        "Uploaded",
        "Read by AI",
        "Checked: needs review",
        "Corrected Total",
        "Checked again: all checks passed → Ready",
        "Sent to the accounting system",
        f"Registered as {nine.accounting_id}",
    ]
    html = _page(clerk, nine)
    assert "What happened" in html
    assert "Printed total ¥147,497 is ¥1 more than subtotal + tax (¥147,496)." in html
    assert f"Accepted as {nine.accounting_id}." in html


def test_registered_page_marks_what_a_person_corrected(clerk, story):
    html = _page(clerk, _invoice("invoice_09.pdf"))
    assert "corrected by clerk · AI read <s>¥147,497</s>" in html
    assert "blue = corrected by a person" in html
    untouched = _page(clerk, _invoice("invoice_01.pdf"))
    assert "As read by AI, no corrections" in untouched
    assert "corrected by" not in untouched


def test_08_story_shows_the_handwriting_decision(clerk, story):
    eight = _invoice("invoice_08.jpg")
    titles = _titles(clerk, eight)
    assert "Corrected Due date" in titles
    assert "Confirmed the handwritten change" in titles
    assert "corrected by clerk · AI read <s>2026-02-25</s>" in _page(clerk, eight)


def test_fix_screen_shows_what_the_ai_read(clerk, samples_read):
    eight = _invoice("invoice_08.jpg")
    save_corrections(eight, _values(eight, total=1), "clerk")  # stays in review
    assert "AI read ¥118,936" in _page(clerk, eight)
    nine = _invoice("invoice_09.pdf")
    save_corrections(nine, _values(nine, due_date=date(2026, 2, 21)), "clerk")
    assert "Corrected by clerk · AI read 2026-02-20" in _page(clerk, nine)


def test_withdrawing_the_handwriting_confirmation_is_on_record(clerk, samples_read):
    eight = _invoice("invoice_08.jpg")
    save_corrections(eight, _values(eight), "clerk", handwriting_checked=True)
    save_corrections(eight, _values(eight), "clerk", handwriting_checked=False)
    kinds = list(eight.decisions.order_by("id").values_list("kind", flat=True))
    assert kinds == [Decision.Kind.HANDWRITING_CONFIRMED, Decision.Kind.HANDWRITING_WITHDRAWN]
    save_corrections(eight, _values(eight), "clerk")  # same answer: nothing new
    assert eight.decisions.count() == 2


def test_supplier_choice_is_on_record(clerk, samples_read):
    nine = _invoice("invoice_09.pdf")
    values = _values(nine, total=147496, registration_no="T3030003000303")
    save_corrections(nine, values, "clerk", supplier_code="P-1004")
    decision = nine.decisions.get()
    assert (decision.kind, decision.value, decision.actor) == (
        Decision.Kind.SUPPLIER_CHOSEN,
        "P-1004",
        "clerk",
    )
    assert "Chose the supplier" in _titles(clerk, nine)


def test_refused_send_is_in_the_story(clerk, story):
    ten = _invoice("invoice_10.jpg")
    RegistrationAttempt.objects.create(
        invoice=ten,
        actor="clerk",
        payload={},
        result=RegistrationAttempt.Result.REJECTED,
        error_code="PARTNER_NOT_FOUND",
        error_message="Unknown partner",
    )
    assert "Refused: PARTNER_NOT_FOUND Unknown partner" in _page(clerk, ten)
    problems = clerk.get(LOG, {"kind": "problem"}).context["events"]
    assert any(e.detail == "Refused: PARTNER_NOT_FOUND Unknown partner" for e in problems)


def test_reopened_blocked_invoice_is_in_the_story(clerk, story):
    ten = _invoice("invoice_10.jpg")
    clerk.post(reverse("invoice-correct", args=[ten.pk]))
    assert _titles(clerk, ten)[-1] == "Opened for correction"
    person = clerk.get(LOG, {"kind": "person"}).context["events"]
    assert any(e.title == "Opened for correction" for e in person)
    problems = clerk.get(LOG, {"kind": "problem"}).context["events"]
    assert not any(e.title == "Opened for correction" for e in problems)


def test_pages_never_show_the_api_key(clerk, story, settings):
    assert settings.ACCOUNTING_API_KEY not in _page(clerk, _invoice("invoice_01.pdf"))
    assert settings.ACCOUNTING_API_KEY not in clerk.get(LOG).content.decode()
