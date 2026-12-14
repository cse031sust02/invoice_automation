"""TASK-008b: upload and reading progress."""

from datetime import timedelta

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management import call_command
from django.urls import reverse
from django.utils import timezone

from apps.invoices.models import Batch, Invoice, Status, StatusChange

from .conftest import SAMPLES_DIR

pytestmark = pytest.mark.django_db


def sample_upload(name: str) -> SimpleUploadedFile:
    return SimpleUploadedFile(name, (SAMPLES_DIR / name).read_bytes())


def test_upload_creates_batch_and_redirects(clerk):
    files = [sample_upload(n) for n in ("invoice_01.pdf", "invoice_09.pdf", "invoice_11.jpg")]
    response = clerk.post(reverse("upload"), {"files": files})
    batch = Batch.objects.get()
    assert response.status_code == 302
    assert response.url == reverse("batch-progress", args=[batch.pk])
    assert list(batch.invoices.values_list("status", flat=True)) == [Status.UPLOADED] * 3


@pytest.mark.parametrize(
    ("files", "message"),
    [
        ([SimpleUploadedFile("notes.txt", b"hello")], "only PDF, JPG and PNG"),
        ([SimpleUploadedFile("fake.pdf", b"not a pdf")], "content is not a PDF"),
        ([SimpleUploadedFile("photo.png", b"\xff\xd8\xff jpeg bytes")], "content is not a PNG"),
        ([], "Choose at least one invoice file"),
    ],
)
def test_upload_refuses_bad_input(clerk, files, message):
    response = clerk.post(reverse("upload"), {"files": files})
    assert response.status_code == 200
    assert message in response.content.decode()
    assert not Invoice.objects.exists()


def test_upload_refuses_large_file(clerk, screens):
    screens.UPLOAD_MAX_BYTES = 1024
    big = SimpleUploadedFile("big.pdf", b"%PDF" + b"x" * 2048)
    response = clerk.post(reverse("upload"), {"files": [big]})
    assert "larger than" in response.content.decode()
    assert not Invoice.objects.exists()


def test_upload_refuses_too_many_files(clerk, screens):
    screens.UPLOAD_MAX_FILES = 2
    files = [sample_upload("invoice_01.pdf") for _ in range(3)]
    response = clerk.post(reverse("upload"), {"files": files})
    assert "at most 2 files" in response.content.decode()
    assert not Invoice.objects.exists()


def test_one_bad_file_saves_nothing(clerk):
    files = [sample_upload("invoice_01.pdf"), SimpleUploadedFile("x.txt", b"x")]
    clerk.post(reverse("upload"), {"files": files})
    assert not Invoice.objects.exists()


def test_progress_json_before_and_after_reading(clerk):
    files = [sample_upload(n) for n in ("invoice_01.pdf", "invoice_09.pdf", "invoice_10.jpg")]
    clerk.post(reverse("upload"), {"files": files})
    batch = Batch.objects.get()
    url = reverse("api-batch-progress", args=[batch.pk])

    before = clerk.get(url).json()
    assert (before["total"], before["done"]) == (3, 0)
    assert {i["stage"] for i in before["invoices"]} == {"waiting"}

    call_command("run_worker", "--once")
    after = clerk.get(url).json()
    assert (after["total"], after["done"]) == (3, 3)
    assert after["counts"] == {
        "ready": 1,
        "needs_review": 1,
        "cannot_register": 1,
        "read_failed": 0,
        "registered": 0,
    }
    first = after["invoices"][0]
    assert first["filename"] == "invoice_01.pdf"
    assert (first["status"], first["stage"], first["amount"]) == ("READY", "done", 334400)
    assert first["supplier"] == "株式会社山田製作所"


def test_progress_page_and_unknown_batch(clerk):
    clerk.post(reverse("upload"), {"files": [sample_upload("invoice_01.pdf")]})
    batch = Batch.objects.get()
    page = clerk.get(reverse("batch-progress", args=[batch.pk]))
    assert page.status_code == 200
    assert "invoice_01.pdf" in page.content.decode()
    assert clerk.get(reverse("api-batch-progress", args=[999])).status_code == 404


# --- Progress feedback ---


def upload_three(clerk):
    files = [sample_upload(n) for n in ("invoice_01.pdf", "invoice_09.pdf", "invoice_10.jpg")]
    clerk.post(reverse("upload"), {"files": files})
    batch = Batch.objects.get()
    return (
        batch,
        list(batch.invoices.order_by("id")),
        reverse("api-batch-progress", args=[batch.pk]),
    )


def test_current_file_and_queue_positions(clerk):
    from apps.invoices.services.status import set_status

    batch, invoices, url = upload_three(clerk)
    set_status(invoices[0], Status.READING, reason="Reading the file.")
    StatusChange.objects.filter(invoice=invoices[0]).update(
        created_at=timezone.now() - timedelta(seconds=12)
    )

    data = clerk.get(url).json()
    assert data["current"]["id"] == invoices[0].pk
    assert data["current"]["filename"] == "invoice_01.pdf"
    assert data["current"]["stage"] == "reading"
    assert 12 <= data["current"]["seconds"] <= 14
    positions = [i["queue_position"] for i in data["invoices"]]
    assert positions == [None, 1, 2]
    assert data["waiting_to_start"] is False


def test_average_and_time_left_from_finished_readings(clerk):
    batch, invoices, url = upload_three(clerk)
    before = clerk.get(url).json()
    assert (before["avg_seconds"], before["eta_seconds"]) == (None, None)

    from apps.invoices.services.reading import read_invoice

    read_invoice(invoices[0])
    # Pretend that reading took 30 s.
    reading = StatusChange.objects.get(invoice=invoices[0], to_status=Status.READING)
    StatusChange.objects.filter(pk=reading.pk).update(
        created_at=reading.created_at - timedelta(seconds=30)
    )

    data = clerk.get(url).json()
    assert data["avg_seconds"] == 30
    assert data["eta_seconds"] == 60  # two files left
    assert [i["queue_position"] for i in data["invoices"]] == [None, 1, 2]


def test_waiting_to_start_only_after_15_seconds_of_nothing(clerk):
    batch, invoices, url = upload_three(clerk)
    assert clerk.get(url).json()["waiting_to_start"] is False

    Invoice.objects.update(created_at=timezone.now() - timedelta(seconds=20))
    assert clerk.get(url).json()["waiting_to_start"] is True

    call_command("run_worker", "--once")
    assert clerk.get(url).json()["waiting_to_start"] is False  # all done


def test_tables_have_preview_links(clerk):
    batch, invoices, url = upload_three(clerk)
    progress = clerk.get(reverse("batch-progress", args=[batch.pk])).content.decode()
    listing = clerk.get(reverse("invoice-list")).content.decode()
    for html in (progress, listing):
        for invoice in invoices:
            assert f'data-preview="{reverse("invoice-file", args=[invoice.pk])}"' in html
        assert 'data-kind="pdf"' in html and 'data-kind="image"' in html
    assert clerk.get(url).json()["invoices"][2]["preview_kind"] == "image"
    for html in (progress, listing):
        assert html.count('class="zoom"') == 3  # magnifier for the large viewer
        assert html.count('class="pv"') == 3
        assert html.count("data-view=") == 6  # the name and the magnifier both open the viewer


def test_invoice_page_opens_the_large_viewer(clerk):
    batch, invoices, url = upload_three(clerk)
    page = clerk.get(reverse("invoice-detail", args=[invoices[2].pk])).content.decode()
    assert "Enlarge &amp; zoom" in page
    assert 'class="zoomable"' in page
    assert "invoices/viewer.js" in page
