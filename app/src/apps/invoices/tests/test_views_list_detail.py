"""TASK-008a: login, invoices list, invoice detail, file view."""

import pytest
from django.core.management import call_command
from django.urls import reverse

from apps.invoices.models import Invoice, Status

pytestmark = pytest.mark.django_db


PAGES = [
    ("invoice-list", []),
    ("upload", []),
    ("batch-progress", [1]),
    ("batch-confirm", [1]),
    ("invoice-detail", [1]),
    ("invoice-file", [1]),
]


@pytest.mark.parametrize(("name", "args"), PAGES)
def test_pages_require_login(client, name, args):
    response = client.get(reverse(name, args=args))
    assert response.status_code == 302
    assert response.url.startswith(reverse("login"))


def test_progress_json_requires_login(client):
    # DRF answers JSON clients with 403 instead of a redirect to the login page.
    assert client.get(reverse("api-batch-progress", args=[1])).status_code == 403


def test_register_requires_login(client):
    response = client.post(reverse("batch-register", args=[1]))
    assert response.status_code == 302 and response.url.startswith(reverse("login"))


def test_health_and_login_stay_public(client, screens):
    assert client.get(reverse("api-health")).status_code == 200
    assert client.get(reverse("login")).status_code == 200


def test_login_with_password(client, user, screens):
    response = client.post(reverse("login"), {"username": "clerk", "password": "pw"})
    assert response.status_code == 302
    assert client.get(reverse("invoice-list")).status_code == 200


def test_ensure_user_creates_then_updates(monkeypatch, django_user_model):
    monkeypatch.setenv("APP_USERNAME", "demo")
    monkeypatch.setenv("APP_PASSWORD", "first")
    call_command("ensure_user")
    monkeypatch.setenv("APP_PASSWORD", "second")
    call_command("ensure_user")
    users = django_user_model.objects.filter(username="demo")
    assert users.count() == 1
    assert users.get().check_password("second")


def test_ensure_user_does_nothing_without_env(monkeypatch, django_user_model):
    monkeypatch.delenv("APP_USERNAME", raising=False)
    monkeypatch.delenv("APP_PASSWORD", raising=False)
    call_command("ensure_user")
    assert not django_user_model.objects.exists()


def test_list_counts_and_reasons(clerk, samples_read):
    response = clerk.get(reverse("invoice-list"))
    counts = response.context["counts"]
    assert (counts["READY"], counts["NEEDS_REVIEW"], counts["CANNOT_REGISTER"]) == (8, 2, 2)
    html = response.content.decode()
    assert "Printed total ¥147,497 is ¥1 more" in html
    assert "not in the accounting system&#x27;s partner list" in html
    assert "Accounting system connected" in html


def test_list_filter(clerk, samples_read):
    response = clerk.get(reverse("invoice-list"), {"status": "NEEDS_REVIEW"})
    names = {r.invoice.original_filename for r in response.context["rows"]}
    assert names == {"invoice_08.jpg", "invoice_09.pdf"}


def test_list_shows_unavailable_accounting_system(clerk, screens):
    screens.ACCOUNTING_API_URL = "http://127.0.0.1:9"
    assert "Accounting system unavailable" in clerk.get(reverse("invoice-list")).content.decode()


def test_detail_shows_checks_and_history(clerk, samples_read):
    invoice = Invoice.objects.get(original_filename="invoice_09.pdf")
    response = clerk.get(reverse("invoice-detail", args=[invoice.pk]))
    assert response.status_code == 200
    assert len(response.context["checks"]) == 8
    html = response.content.decode()
    assert "5. Total" in html and "✕" in html
    assert "What happened" in html and "Read by AI" in html  # the timeline (SPEC-010)
    assert "<iframe" in html  # PDFs are shown in a frame


def test_detail_image_and_404(clerk, samples_read):
    invoice = Invoice.objects.get(original_filename="invoice_11.jpg")
    assert "<img" in clerk.get(reverse("invoice-detail", args=[invoice.pk])).content.decode()
    assert clerk.get(reverse("invoice-detail", args=[99999])).status_code == 404


def test_file_view_returns_the_upload(clerk, samples_read):
    invoice = Invoice.objects.get(original_filename="invoice_01.pdf")
    response = clerk.get(reverse("invoice-file", args=[invoice.pk]))
    assert response.status_code == 200
    assert response["Content-Type"] == "application/pdf"
    assert response["X-Frame-Options"] == "SAMEORIGIN"
    assert b"".join(response.streaming_content).startswith(b"%PDF")


def test_registered_invoice_shows_accounting_id(clerk, samples_read):
    Invoice.objects.filter(original_filename="invoice_01.pdf").update(
        status=Status.REGISTERED, accounting_id="ACC-0042"
    )
    assert "ACC-0042" in clerk.get(reverse("invoice-list")).content.decode()
