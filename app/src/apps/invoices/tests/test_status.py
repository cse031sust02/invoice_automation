"""TASK-006a: models, status transitions and the status log."""

import re

import pytest
from django.core.files.base import ContentFile

from apps.invoices.models import Batch, Invoice, Status, StatusChange
from apps.invoices.services.status import ALLOWED, InvalidTransition, set_status

pytestmark = pytest.mark.django_db


@pytest.fixture(autouse=True)
def _media(settings, tmp_path):
    settings.MEDIA_ROOT = tmp_path


def make_invoice(status=Status.UPLOADED) -> Invoice:
    invoice = Invoice(batch=Batch.objects.create(), original_filename="a.pdf", sha256="x")
    invoice.file.save("a.pdf", ContentFile(b"%PDF"), save=False)
    invoice.status = status
    invoice.save()
    return invoice


ALL_PAIRS = [(a, b) for a in Status.values for b in Status.values]


@pytest.mark.parametrize(("from_status", "to_status"), ALL_PAIRS)
def test_transitions(from_status, to_status):
    invoice = make_invoice(from_status)
    if to_status in ALLOWED[from_status]:
        change = set_status(invoice, to_status, actor="clerk", reason="why")
        invoice.refresh_from_db()
        assert invoice.status == to_status
        assert (change.from_status, change.to_status, change.actor, change.reason) == (
            from_status,
            to_status,
            "clerk",
            "why",
        )
    else:
        with pytest.raises(InvalidTransition):
            set_status(invoice, to_status)
        invoice.refresh_from_db()
        assert invoice.status == from_status
        assert not StatusChange.objects.exists()


def test_registered_and_rejected_are_final():
    assert ALLOWED[Status.REGISTERED] == set()
    assert ALLOWED[Status.REJECTED] == set()


def test_registered_only_from_registering():
    sources = {s for s, targets in ALLOWED.items() if Status.REGISTERED in targets}
    assert sources == {Status.REGISTERING}
    sources = {s for s, targets in ALLOWED.items() if Status.REGISTERING in targets}
    assert sources == {Status.READY}


def test_log_keeps_every_change_in_order():
    invoice = make_invoice()
    set_status(invoice, Status.READING)
    set_status(invoice, Status.READY, reason="All checks passed")
    history = list(invoice.history.order_by("id").values_list("from_status", "to_status"))
    assert history == [(Status.UPLOADED, Status.READING), (Status.READING, Status.READY)]


def test_uploaded_file_gets_a_generated_name():
    invoice = make_invoice()
    assert invoice.original_filename == "a.pdf"
    # invoices/<32 hex chars>.pdf: the uploaded name is never used
    assert re.fullmatch(r"invoices/[0-9a-f]{32}\.pdf", invoice.file.name), invoice.file.name
